# v261 — Event logging, part 3: scan and quote events, alert/exit events, refresher, host CLI and backups

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v261-event-logging-design.md](../specs/2026-12-02-v261-event-logging-design.md)
**Index:** [2026-12-03-v261-event-logging_0-index.md](2026-12-03-v261-event-logging_0-index.md) — Global Constraints, Contracts, Parallelisation and the task ledger live there; every task below implicitly includes them.

Tasks V261-11..V261-14. All run after V261-3 (strict mode, the autouse
`_events_strict_sandbox` fixture in `tests/conftest.py`). V261-12 also after
V261-4 (same `loops.py`) and V261-11 (`seconds_since_scan_start`); V261-13
after V261-6 (`install_event_handlers`).

**Shared test pattern for this part** (the same as part 2). Emit-site tests
never read event files: they replace `swingbot.core.infra.events.emit` with a
recorder that still enforces the catalogue, so a missing field fails exactly
as strict mode would. Every instrumented module calls `events.emit(...)`
through the module attribute (`from swingbot.core.infra import events`), never
a `from ... import emit` binding, so the recorder intercepts it:

```python
@pytest.fixture
def emitted(monkeypatch):
    """(name, fields) per emit, in order; a catalogue problem fails the test."""
    seen = []

    def fake(name, **fields):
        assert event_catalogue.problem(name, fields) is None, event_catalogue.problem(name, fields)
        seen.append((name, fields))

    monkeypatch.setattr(events, "emit", fake)
    return seen
```

(`from swingbot.core.infra import event_catalogue, events`.) Each test file
below carries its own copy. The one exception is V261-14: the host CLI calls
`events.record(...)` directly and its tests read the written file.

**`events.emit` never raises** except `events.EventCatalogueError` in strict
mode (V261-3). Emit sites therefore need no `try` of their own; the two
`scan_events` emitters below guard only their own arithmetic on scan data and
always re-raise `EventCatalogueError`, so strict mode keeps biting.

---

# Phase 1 — Scan, quote, alert and exit events

### Task V261-11: `scan.finished` and `quotes.summary` from the scan

**Model:** sonnet — two small new modules plus three one-line calls into the largest function in the scan pipeline, where placement matters.

**Files:**
- Create: `swingbot/core/infra/percentiles.py`
- Create: `swingbot/core/scanning/scan_events.py`
- Modify: `swingbot/core/scanning/scan_run.py` — import group (l.50-51) and three one-line calls in `_sync_run_scan` (after l.650, after l.693, after l.1489)
- Create: `tests/infra/test_percentiles.py` (suite `infra`)
- Create: `tests/scanning/test_scan_events.py` (suite `scanning`)

**Interfaces:**
- Consumes: `events.emit(name, **fields)`, `events.EventCatalogueError` (V261-2/V261-3); catalogue rows `scan.finished` → `duration_s`, `tickers`, `phases_s`, `alerts`, `errors`; `quotes.summary` → `by_source`, `age_s_p50`, `age_s_p95`, `age_s_max`, `missing`; `swallowed(log, tag, exc, ...)` and `snapshot()` (exist, `swingbot/core/infra/swallowed.py:62,77`); `fetch.fetch_stats()["price_sources"]` (exists, `fetch.py:53-55`).
- Produces (index `## Contracts`):
  - `percentiles.percentile(values: Sequence[float], q: float) -> float | None` — V261-15 consumes it.
  - `scan_events.mark_scan_started(now: float | None = None) -> None`
  - `scan_events.seconds_since_scan_start(now: float | None = None) -> float | None` — V261-12 consumes it.
  - `scan_events.quotes_summary(sources: Mapping[str, int], ages_s: Sequence[float] = ()) -> dict`
  - `scan_events.emit_quotes_summary(sources, ages_s=()) -> None`
  - `scan_events.emit_scan_finished(scan_stats: Mapping) -> None`
  - swallow tags `infra.scan_events.quotes_summary`, `infra.scan_events.scan_finished`.

**Design.**

- **Sources.** `quotes.summary` reads today's `fetch_stats()["price_sources"]`:
  per-ticker counts keyed by source. Exactly one key means *missing*:
  `"none"`. **Every other key, known or not, is a priced source** and goes
  into `by_source` as it is. v260 B2 (its plan index is committed,
  `2e9d073a`; it may or may not be merged when this task runs) adds `cache`
  and `stale` to `fetch._PRICE_SOURCE_KEYS`; under this rule both count as
  priced, not missing, with no code change here, so the task works whether
  or not v260 has merged. Do **not** hard-code the source list: an unknown
  key is a source. A count is coerced to `int`; a count that is not a number
  is skipped.
- **Ages.** No per-quote age reaches the scan (`scan_run.py:692`), so the
  scan passes none: `age_s_p50/p95/max` are `null` until spec 3 passes ages
  through `emit_quotes_summary(sources, ages_s)` (index `## Handoff`).
- **Scan start.** `mark_scan_started()` stamps wall-clock `time.time()` in a
  module global at the top of `_sync_run_scan`; `seconds_since_scan_start()`
  is the interim `signal_to_post_s` of `alert.posted` (V261-12).
- **Guards.** `emit_quotes_summary` sits outside any `try` in the scan, so it
  guards its own arithmetic; `emit_scan_finished` does the same. Both build
  their fields inside a `try` that hands everything to `swallowed(...)` at
  WARNING, and call `events.emit` **after** it, so a strict-mode
  `EventCatalogueError` propagates.
- `_sync_run_scan` only gains three one-line calls (Global Constraints): no
  new branch.

- [ ] **Step 1: Write the failing percentile tests** — `tests/infra/test_percentiles.py`

```python
"""v261: percentile maths shared by the scan's quotes.summary and the summariser."""
import math

import pytest

from swingbot.core.infra.percentiles import percentile


@pytest.mark.parametrize("values, q, expected", [
    ([1, 2, 3, 4], 50, 2.5),
    ([1, 2, 3, 4], 95, 3.85),
    ([1, 2, 3, 4], 90, 3.7),
    ([1, 2, 3, 4], 0, 1.0),
    ([1, 2, 3, 4], 100, 4.0),
    ([4, 1, 3, 2], 50, 2.5),                  # input order does not matter
    ([7], 50, 7.0),
    ([7], 95, 7.0),
    ([0.1, 0.2, 0.4], 50, 0.2),
    ([1, 2], 33.3333, 1.333),                 # rounded to 3 dp
])
def test_linear_interpolation_between_closest_ranks(values, q, expected):
    assert percentile(values, q) == expected


def test_no_values_is_none_not_zero():
    assert percentile([], 50) is None
    assert percentile((), 95) is None


def test_non_finite_and_none_values_are_ignored():
    assert percentile([1, None, float("nan"), 3, float("inf")], 50) == 2.0
    assert percentile([None, float("nan")], 50) is None


def test_a_generator_is_accepted():
    assert percentile((x for x in [10, 20, 30]), 50) == 20.0


@pytest.mark.parametrize("q", [-1, 100.5, float("nan")])
def test_q_outside_0_to_100_raises(q):
    with pytest.raises(ValueError):
        percentile([1, 2, 3], q)


def test_the_result_is_a_plain_float():
    out = percentile([1, 2, 3], 50)
    assert type(out) is float and not math.isnan(out)
```

- [ ] **Step 2: Write the failing scan-events tests** — `tests/scanning/test_scan_events.py`

```python
"""v261: the scan's `quotes.summary` and `scan.finished` events, and the scan-start
clock behind alert.posted's interim signal_to_post_s."""
import inspect

import pytest

from swingbot.core.infra import event_catalogue, events
from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.scanning import scan_events, scan_run


@pytest.fixture
def emitted(monkeypatch):
    """(name, fields) per emit, in order; a catalogue problem fails the test."""
    seen = []

    def fake(name, **fields):
        assert event_catalogue.problem(name, fields) is None, event_catalogue.problem(name, fields)
        seen.append((name, fields))

    monkeypatch.setattr(events, "emit", fake)
    return seen


@pytest.fixture(autouse=True)
def _fresh_clock(monkeypatch):
    monkeypatch.setattr(scan_events, "_started_at", None)


def _swallowed(tag: str) -> int:
    return swallowed_mod.snapshot().get(tag, {}).get("count", 0)


# --- quotes_summary ---------------------------------------------------------

TODAY_SOURCES = {"alpaca": 80, "yfinance": 5, "yfinance-fallback": 3,
                 "yfinance-old-print": 1, "none": 3}


def test_none_is_missing_and_every_other_key_is_a_source():
    out = scan_events.quotes_summary(TODAY_SOURCES)
    assert out == {"by_source": {"alpaca": 80, "yfinance": 5, "yfinance-fallback": 3,
                                 "yfinance-old-print": 1},
                   "age_s_p50": None, "age_s_p95": None, "age_s_max": None, "missing": 3}


def test_v260_cache_and_stale_count_as_priced_not_missing():
    """v260 B2 adds `cache` and `stale` to the price-source keys; they are priced
    quotes. Unknown keys are sources too, so this holds before and after v260."""
    out = scan_events.quotes_summary({"alpaca": 10, "cache": 70, "stale": 4, "none": 2})
    assert out["by_source"] == {"alpaca": 10, "cache": 70, "stale": 4}
    assert out["missing"] == 2


def test_an_unknown_source_key_is_kept_as_a_source():
    out = scan_events.quotes_summary({"some-new-feed": 6})
    assert out["by_source"] == {"some-new-feed": 6} and out["missing"] == 0


def test_empty_sources_mean_nothing_priced_and_nothing_missing():
    out = scan_events.quotes_summary({})
    assert out["by_source"] == {} and out["missing"] == 0


def test_counts_are_ints_and_a_non_numeric_count_is_skipped():
    out = scan_events.quotes_summary({"alpaca": 4.0, "yfinance": "n/a", "none": "2"})
    assert out["by_source"] == {"alpaca": 4} and out["missing"] == 2
    assert type(out["by_source"]["alpaca"]) is int


def test_ages_give_p50_p95_and_max():
    out = scan_events.quotes_summary({"alpaca": 4}, ages_s=[1.0, 2.0, 3.0, 4.0])
    assert (out["age_s_p50"], out["age_s_p95"], out["age_s_max"]) == (2.5, 3.85, 4.0)


def test_emit_quotes_summary_writes_one_complete_event(emitted):
    scan_events.emit_quotes_summary(TODAY_SOURCES)
    [(name, fields)] = emitted
    assert name == "quotes.summary"
    assert fields["missing"] == 3 and fields["age_s_max"] is None


def test_a_broken_sources_value_is_swallowed_not_raised(emitted):
    before = _swallowed("infra.scan_events.quotes_summary")
    scan_events.emit_quotes_summary(None)          # not a mapping
    assert emitted == []
    assert _swallowed("infra.scan_events.quotes_summary") == before + 1


def test_a_catalogue_violation_still_raises(monkeypatch):
    def strict_fail(name, **fields):
        raise events.EventCatalogueError("event 'quotes.summary' missing: missing")
    monkeypatch.setattr(events, "emit", strict_fail)
    with pytest.raises(events.EventCatalogueError):
        scan_events.emit_quotes_summary({"alpaca": 1})


# --- scan.finished ------------------------------------------------------------

SCAN_STATS = {"duration_s": 61.2, "tickers": 92, "errors": 1, "alerts": 3, "signals": 9,
              "phases_s": {"crawl": 20.1, "live_prices": 1.4, "analysis": 35.0, "finalize": 0.3},
              "price_sources": {"alpaca": 90}, "data_sources": {"alpaca": 91}}


def test_scan_finished_carries_the_five_catalogue_fields_only(emitted):
    scan_events.emit_scan_finished(SCAN_STATS)
    [(name, fields)] = emitted
    assert name == "scan.finished"
    assert fields == {"duration_s": 61.2, "tickers": 92, "errors": 1, "alerts": 3,
                      "phases_s": {"crawl": 20.1, "live_prices": 1.4, "analysis": 35.0,
                                   "finalize": 0.3}}


def test_scan_finished_copies_the_phase_dict(emitted):
    stats = {**SCAN_STATS, "phases_s": dict(SCAN_STATS["phases_s"])}
    scan_events.emit_scan_finished(stats)
    stats["phases_s"]["crawl"] = 999.0
    assert emitted[0][1]["phases_s"]["crawl"] == 20.1


def test_scan_stats_missing_a_key_are_swallowed(emitted):
    before = _swallowed("infra.scan_events.scan_finished")
    scan_events.emit_scan_finished({"duration_s": 1.0})
    assert emitted == []
    assert _swallowed("infra.scan_events.scan_finished") == before + 1


# --- scan-start clock ---------------------------------------------------------

def test_no_scan_yet_means_no_elapsed_time():
    assert scan_events.seconds_since_scan_start(now=1000.0) is None


def test_elapsed_time_since_the_last_mark():
    scan_events.mark_scan_started(now=1000.0)
    assert scan_events.seconds_since_scan_start(now=1061.25) == 61.25
    scan_events.mark_scan_started(now=2000.0)
    assert scan_events.seconds_since_scan_start(now=2000.5) == 0.5


def test_a_clock_step_backwards_reads_zero_not_negative():
    scan_events.mark_scan_started(now=1000.0)
    assert scan_events.seconds_since_scan_start(now=990.0) == 0.0


def test_the_default_clock_is_wall_time(monkeypatch):
    monkeypatch.setattr(scan_events.time, "time", lambda: 500.0)
    scan_events.mark_scan_started()
    monkeypatch.setattr(scan_events.time, "time", lambda: 503.0)
    assert scan_events.seconds_since_scan_start() == 3.0


# --- wiring (source check, the pattern of test_provider_health.py:160) --------

def test_the_scan_marks_its_start_emits_quotes_and_scan_finished():
    source = inspect.getsource(scan_run._sync_run_scan)
    reset = source.index("fetch.reset_fetch_stats()")
    mark = source.index("scan_events.mark_scan_started()")
    live = source.index('_finish_phase("live_prices")')
    quotes = source.index('scan_events.emit_quotes_summary(fetch.fetch_stats()["price_sources"])')
    row = source.index("telemetry.log_scan_telemetry(scan_stats)")
    finished = source.index("scan_events.emit_scan_finished(scan_stats)")
    assert reset < mark < live < quotes < row < finished
```

- [ ] **Step 3: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/infra/test_percentiles.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'swingbot.core.infra.percentiles'`.

Run: `python scripts/dev/testrun.py file tests/scanning/test_scan_events.py`
Expected: FAIL — `ImportError: cannot import name 'scan_events'`.

- [ ] **Step 4: Create `swingbot/core/infra/percentiles.py`**

Stdlib only (`math`, `collections.abc.Iterable`). Docstring: linear
interpolation between closest ranks (numpy's default `linear` method), used
by `scan_events` and the events summariser (V261-15). `percentile(values, q)`:

- `q` not a finite number in `0..100` → `ValueError(f"q must be in 0..100, got {q!r}")`.
- Keep only `int`/`float` values (a `bool` is not a number here) that are finite — `None`, NaN and ±inf are dropped; sort.
- No values left → `None`.
- `pos = (n - 1) * q / 100`; `lo = math.floor(pos)`; `hi = min(lo + 1, n - 1)`;
  result `xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)`, returned as `round(float(result), 3)`.

- [ ] **Step 5: Create `swingbot/core/scanning/scan_events.py`**

Imports: `logging`, `math`, `time`, `collections.abc.Mapping`/`Sequence`,
`from swingbot.core.infra import events`,
`from swingbot.core.infra.percentiles import percentile`,
`from swingbot.core.infra.swallowed import swallowed` (bare-name call: the
ratchet only counts `swallowed(...)`). `log = logging.getLogger(__name__)`;
`MISSING_KEY = "none"`; `_SCAN_KEYS = ("duration_s", "tickers", "phases_s", "alerts", "errors")`;
`_started_at: float | None = None`.

Docstring: v261 scan events; the sources rule from **Design** in three lines,
naming v260's `cache`/`stale` as priced; ages are `null` until spec 3.

- `mark_scan_started(now=None)`: `global _started_at`; `_started_at = time.time() if now is None else float(now)`.
- `seconds_since_scan_start(now=None)`: `None` when `_started_at is None`; else `round(max(0.0, (time.time() if now is None else now) - _started_at), 3)`.
- `_count(value) -> int | None`: `int(value)` for an `int`/`float` that is not a `bool`; `int(float(value))` for a numeric `str`; otherwise (and on `ValueError`) `None`. Catch `ValueError` only — not `Exception`.
- `quotes_summary(sources, ages_s=())`: for each `key, value in sources.items()`: `n = _count(value)`; skip `None`; `key == MISSING_KEY` → `missing += n`; any other key → `by_source[key] = n`. Ages: `finite = [float(a) for a in ages_s if isinstance(a, (int, float)) and math.isfinite(a)]`; `age_s_p50 = percentile(finite, 50)`, `age_s_p95 = percentile(finite, 95)`, `age_s_max = round(max(finite), 3) if finite else None`. Return the five keys in the contract's order (`by_source`, `age_s_p50`, `age_s_p95`, `age_s_max`, `missing`).
- `emit_scan_finished(scan_stats)` (the shape `emit_quotes_summary` shares):

```python
def emit_scan_finished(scan_stats) -> None:
    """One `scan.finished` per scan, from the telemetry row's own values."""
    try:
        fields = {key: scan_stats[key] for key in _SCAN_KEYS}
        fields["phases_s"] = dict(fields["phases_s"])
    except Exception as exc:  # noqa: BLE001 - a malformed row never stops the scan
        swallowed(log, "infra.scan_events.scan_finished", exc, level=logging.WARNING)
        return
    events.emit("scan.finished", **fields)
```

- `emit_quotes_summary(sources, ages_s=())`: `summary = quotes_summary(sources, ages_s)` inside the same `try`/`except Exception` shape (tag `infra.scan_events.quotes_summary`; `None` sources raise `AttributeError` there), then `events.emit("quotes.summary", **summary)` after it.

- [ ] **Step 6: Wire `swingbot/core/scanning/scan_run.py`**

Add `scan_events` to the `from . import (...)` group (l.50-51), after
`runstate`. Three one-line calls in `_sync_run_scan`, nothing else:

1. After `fetch.reset_fetch_stats()` (l.650):
   `scan_events.mark_scan_started()          # v261: alert.posted's interim signal_to_post_s`
2. After `_finish_phase("live_prices")` (l.693):
   `scan_events.emit_quotes_summary(fetch.fetch_stats()["price_sources"])   # v261; ages n/a until spec 3`
3. Inside the telemetry `try`, after `telemetry.log_scan_telemetry(scan_stats)` (l.1489):
   `scan_events.emit_scan_finished(scan_stats)   # v261: where the telemetry row is written`

- [ ] **Step 7: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/infra/test_percentiles.py`
Expected: PASS (17 passed).

Run: `python scripts/dev/testrun.py file tests/scanning/test_scan_events.py`
Expected: PASS (17 passed).

Run: `python scripts/dev/testrun.py suite scanning`
Expected: `0 failed`. Existing scan tests now emit both events under the strict sandbox; a failure is an emit-site field problem to fix, never a reason to relax strict mode.

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: PASS (two new valid, unique `infra.` tags; the untagged count unchanged).

Run: `python -m radon cc -s -n C swingbot/core/infra/percentiles.py swingbot/core/scanning/scan_events.py`
Expected: no output.

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/infra/percentiles.py swingbot/core/scanning/scan_events.py swingbot/core/scanning/scan_run.py tests/infra/test_percentiles.py tests/scanning/test_scan_events.py
git commit -m "feat(v261): scan.finished and quotes.summary events from the scan"
```

### Task V261-12: `alert.posted` and `exit.detected`

**Model:** sonnet — two emit helpers on the Discord delivery and position-monitor paths, where existing tests pass partial fakes.

**Files:**
- Modify: `swingbot/commands/scanning/alerts.py` — imports (l.7-19), new helper `_emit_alert_posted` above `_post_alert`, one call in `_post_alert` (l.238-255)
- Modify: `swingbot/commands/scanning/loops.py` — imports (l.9-28), new `_EXIT_KINDS` / `_emit_exits` above `_check_open_ticker`, two calls inside it (l.638-670)
- Create: `tests/commands/test_latency_events.py` (suite `discord`)

**Interfaces:**
- Consumes: `events.emit` (V261-2); `scan_events.seconds_since_scan_start(now=None) -> float | None` (V261-11); catalogue rows `alert.posted` → `ticker`, `horizon`, `direction`, `signal_to_post_s`; `exit.detected` → `ticker`, `kind`, `touch_to_detect_s`; `event_catalogue.EXIT_KINDS = ("stop", "target", "time")` (V261-2). `TradePlanV2.ticker`, `.horizon_key`, `.direction` (exist, `plan_types.py:24-29`).
- Produces: nothing for later tasks. The field names are fixed by the spec (§ Field names are fixed here); spec 4 fills the values and may not rename them.

**Design.**

- **`alert.posted`** fires once per full alert that Discord accepted: in
  `_post_alert`, right after `log_posted(...)` (after `send_to.send` returned,
  so a failed send emits nothing). The simple-channel mirror (`_mirror`) emits
  nothing — one alert, one event. A plan-less legacy alert emits nothing
  (index `## Handoff`). Fields: `ticker`, `horizon` = `plan.horizon_key`,
  `direction` = `plan.direction` (`"bullish"`/`"bearish"`), and
  `signal_to_post_s` = `scan_events.seconds_since_scan_start()` — the interim
  scan-start→post time the catalogue row names; `null` before the process's
  first scan (an alert posted from a path that never scanned). Read the plan's
  attributes with `getattr(plan, name, None)`: tests across `tests/commands/`
  pass partial plan fakes, and the catalogue checks presence, not values.
- **`exit.detected`** fires in `_check_open_ticker` for each trade the
  position monitor closed: `close_if_live_price_hit` returns trades with
  `status` `"loss"` → kind `stop`, `"win"` → kind `target`
  (`performance.py:1838-1849`); `check_near_tp_timeout` closes are kind
  `time` (the near-TP timeout/stall exit). A close record whose status is
  neither is skipped (it cannot be classified). `ticker` is the function's
  own argument; `touch_to_detect_s` is `None` (n/a) until spec 4. Calls sit
  inside the existing `if closed:` / `if near_tp_closed:` blocks, so
  `_check_open_ticker` gains no branch.
- **Not covered here (spec 4):** plan-linked (v2) trades close through
  `plan_manager.run_manager_tick` (`PlanEvent(..., "closed", ...)`), not
  through `_check_open_ticker`. Those exits emit no `exit.detected` in v261;
  the ledger confines this task to `_check_open_ticker`, and spec 4 owns the
  precise detection timing for both paths.
- `events.emit` never raises outside strict mode, so neither helper has a
  `try`.

- [ ] **Step 1: Write the failing tests** — `tests/commands/test_latency_events.py`

```python
"""v261: `alert.posted` from the alert delivery path and `exit.detected` from the
position monitor. Values are interim until spec 4: signal_to_post_s is the time
since the last scan started, touch_to_detect_s is null.

No pytest-asyncio in this repo -- coroutines are driven with asyncio.run()."""
import asyncio
from types import SimpleNamespace

import pytest

from swingbot.commands.scanning import alerts, loops
from swingbot.core.infra import event_catalogue, events
from swingbot.core.scanning import scan_events


@pytest.fixture
def emitted(monkeypatch):
    """(name, fields) per emit, in order; a catalogue problem fails the test."""
    seen = []

    def fake(name, **fields):
        assert event_catalogue.problem(name, fields) is None, event_catalogue.problem(name, fields)
        seen.append((name, fields))

    monkeypatch.setattr(events, "emit", fake)
    return seen


def _run(coro):
    return asyncio.run(coro)


# --- alert.posted ------------------------------------------------------------

class _Channel:
    def __init__(self, fail: bool = False):
        self.fail, self.sent = fail, []

    async def send(self, **kwargs):
        if self.fail:
            raise RuntimeError("discord down")
        self.sent.append(kwargs)
        return SimpleNamespace(id=1)


class _View:
    def __init__(self, plan_id, author_id=None):
        self.plan_id, self.message = plan_id, None


PLAN = SimpleNamespace(plan_id="p-1", ticker="AAPL", horizon_key="2w", direction="bullish")


@pytest.fixture
def quiet_post(monkeypatch):
    monkeypatch.setattr(alerts.ui, "push_kwargs", lambda embed, **kw: {"embed": embed})
    monkeypatch.setattr(alerts, "log_posted", lambda *a, **k: None)


def _post(channel, plan):
    return _run(alerts._post_alert(channel, "EMBED", None, plan, False, _View))


def test_a_posted_plan_alert_is_one_event_with_the_scan_start_latency(emitted, quiet_post, monkeypatch):
    monkeypatch.setattr(scan_events, "seconds_since_scan_start", lambda now=None: 42.5)
    _post(_Channel(), PLAN)
    assert emitted == [("alert.posted", {"ticker": "AAPL", "horizon": "2w",
                                         "direction": "bullish", "signal_to_post_s": 42.5})]


def test_before_any_scan_the_latency_is_null_not_zero(emitted, quiet_post, monkeypatch):
    monkeypatch.setattr(scan_events, "_started_at", None)
    _post(_Channel(), PLAN)
    [(_, fields)] = emitted
    assert fields["signal_to_post_s"] is None


def test_a_bearish_plan_keeps_its_direction(emitted, quiet_post):
    _post(_Channel(), SimpleNamespace(plan_id="p-2", ticker="TSLA", horizon_key="3m",
                                      direction="bearish"))
    assert emitted[0][1]["direction"] == "bearish" and emitted[0][1]["horizon"] == "3m"


def test_a_legacy_alert_without_a_plan_emits_nothing(emitted, quiet_post):
    _post(_Channel(), None)
    assert emitted == []


def test_a_failed_send_emits_nothing_and_still_raises(emitted, quiet_post):
    with pytest.raises(RuntimeError, match="discord down"):
        _post(_Channel(fail=True), PLAN)
    assert emitted == []


def test_a_partial_plan_fake_still_emits_a_complete_event(emitted, quiet_post):
    _post(_Channel(), SimpleNamespace(plan_id="p-3", ticker="MSFT"))
    [(_, fields)] = emitted
    assert (fields["ticker"], fields["horizon"], fields["direction"]) == ("MSFT", None, None)


# --- exit.detected -----------------------------------------------------------

@pytest.fixture
def closes(monkeypatch):
    results = {}

    def fake(name):
        def _call(ticker, live):
            out = results.get(name, [])
            if isinstance(out, Exception):
                raise out
            return out
        return _call

    monkeypatch.setattr(loops.trade_log, "close_if_live_price_hit", fake("close"))
    monkeypatch.setattr(loops.trade_log, "check_near_tp_timeout", fake("near_tp"))
    return results


def _exit(ticker, kind):
    return ("exit.detected", {"ticker": ticker, "kind": kind, "touch_to_detect_s": None})


def test_stop_and_target_hits_map_from_the_close_status(emitted, closes):
    closes["close"] = [{"id": "t1", "status": "loss"}, {"id": "t2", "status": "win"}]
    _run(loops._check_open_ticker("AAPL", 100.0))
    assert emitted == [_exit("AAPL", "stop"), _exit("AAPL", "target")]


def test_a_near_tp_timeout_close_is_a_time_exit(emitted, closes):
    closes["near_tp"] = [{"id": "t3", "status": "win"}]
    _run(loops._check_open_ticker("NVDA", 50.0))
    assert emitted == [_exit("NVDA", "time")]


def test_both_paths_in_one_tick_emit_in_order(emitted, closes):
    closes["close"] = [{"id": "t1", "status": "loss"}]
    closes["near_tp"] = [{"id": "t2", "status": "win"}]
    _run(loops._check_open_ticker("AAPL", 100.0))
    assert [f["kind"] for _, f in emitted] == ["stop", "time"]


def test_an_unclassifiable_close_status_is_skipped(emitted, closes):
    closes["close"] = [{"id": "t1", "status": "cancelled"}, {"id": "t2"}]
    _run(loops._check_open_ticker("AAPL", 100.0))
    assert emitted == []


def test_no_close_no_event(emitted, closes):
    _run(loops._check_open_ticker("AAPL", 100.0))
    assert emitted == []


def test_a_raising_close_emits_nothing(emitted, closes):
    closes["close"] = RuntimeError("db gone")
    assert _run(loops._check_open_ticker("AAPL", 100.0)) == ([], True)
    assert emitted == []


def test_every_kind_used_is_in_the_catalogue_enum():
    assert set(loops._EXIT_KINDS.values()) | {"time"} <= set(event_catalogue.EXIT_KINDS)
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_latency_events.py`
Expected: FAIL — the alert tests see `emitted == []`; the exit tests see `[]`; the last fails with `AttributeError: module ... loops has no attribute '_EXIT_KINDS'`.

- [ ] **Step 3: Implement in `swingbot/commands/scanning/alerts.py`**

Imports: `from swingbot.core.infra import events` (beside the other
`swingbot.core.infra` imports, l.12-14) and
`from swingbot.core.scanning import scan_events` (after l.10).

`_emit_alert_posted(plan) -> None`, above `_post_alert`: returns at once when
`plan is None`; otherwise
`events.emit("alert.posted", ticker=getattr(plan, "ticker", None), horizon=getattr(plan, "horizon_key", None), direction=getattr(plan, "direction", None), signal_to_post_s=scan_events.seconds_since_scan_start())`.
Docstring: one event per full alert Discord accepted; interim latency =
time since the last scan started (spec 4 makes it precise); plan-less alerts
emit nothing.

In `_post_alert`, one line directly after
`log_posted(embed, getattr(plan, "ticker", None), send_to)`:
`_emit_alert_posted(plan)   # v261`.

- [ ] **Step 4: Implement in `swingbot/commands/scanning/loops.py`**

Import `from swingbot.core.infra import events` (beside the other
`swingbot.core.infra` imports, l.15-20). Above `_check_open_ticker`:

```python
#: v261: close_if_live_price_hit's trade status -> exit.detected kind. The
#: near-TP timeout/stall close is kind "time"; anything else is not classified.
_EXIT_KINDS = {"loss": "stop", "win": "target"}


def _emit_exits(ticker: str, trades: list, kind: str | None = None) -> None:
    """One `exit.detected` per closed trade; touch_to_detect_s is null until spec 4."""
    for trade in trades:
        exit_kind = kind or _EXIT_KINDS.get(trade.get("status"))
        if exit_kind is not None:
            events.emit("exit.detected", ticker=ticker, kind=exit_kind, touch_to_detect_s=None)
```

In `_check_open_ticker`: inside `if closed:` after `closed_all.extend(closed)`
add `_emit_exits(ticker, closed)`; inside `if near_tp_closed:` after
`closed_all.extend(near_tp_closed)` add `_emit_exits(ticker, near_tp_closed, kind="time")`.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_latency_events.py`
Expected: PASS (13 passed).

Run: `python scripts/dev/testrun.py file tests/commands/test_trade_monitor_checks.py`
Expected: PASS — its `{"id": ...}` close records carry no status (the close path skips them) and its near-TP records emit complete `time` events under the strict sandbox.

Run: `python scripts/dev/testrun.py suite discord`
Expected: `0 failed` — every alert-delivery test now emits under strict mode; fix an emit-site field, never relax strict mode.

Run: `python -m radon cc -s -n C swingbot/commands/scanning/alerts.py swingbot/commands/scanning/loops.py`
Expected: no line for `_emit_alert_posted`, `_post_alert`, `_emit_exits` or `_check_open_ticker` (any other line is a pre-existing legacy function, unchanged).

- [ ] **Step 6: Commit**

```bash
git add swingbot/commands/scanning/alerts.py swingbot/commands/scanning/loops.py tests/commands/test_latency_events.py
git commit -m "feat(v261): alert.posted and exit.detected events"
```

### Task V261-13: Refresher log file, handlers and `refresher.job`

**Model:** sonnet — replaces a process's logging setup and wraps the refresher's step loop; root-logger leaks between tests are the trap.

**Files:**
- Modify: `swingbot/refresher/__main__.py:1-12` (imports, `main`'s first statement)
- Modify: `swingbot/refresher/loop.py` — imports (l.19-37), new `_items` / `_job_name` / `_emit_job` above `_run_steps`, `_run_steps` (l.108-115)
- Modify: `tests/refresher/test_loop.py:143-146` (`test_main_runs_the_loop_with_a_stop_event` now isolates logging) — **not in the index ledger's file list for this task**: `main` now configures root logging, so the existing test would write `logs/refresher.log` and leak handlers without this edit
- Create: `tests/refresher/test_refresher_events.py` (suite `refresher`)

**Interfaces:**
- Consumes: `config.REFRESHER_LOG_FILE`, `config.LOG_LEVEL` (V261-1 / exists); `logsetup.configure_logging(log_file, level, *, max_bytes, backups)` (exists, `logsetup.py:64`; installs a console `StreamHandler` and a `RotatingFileHandler`, both with `ScanIdFilter`, idempotently); `event_handlers.install_event_handlers()` (V261-6; marks handlers `_swingbot_events = True`); fixture `restore_root_logging` (`tests/conftest.py:213`, extended by V261-6 to uninstall the event handlers); `events.emit` (V261-2); catalogue row `refresher.job` → `job`, `duration_s`, `outcome`, `items`.
- Produces: the `logs/refresher.log` file V261-19 lists as the Logs page's `refresher` source. Nothing else for later tasks.

**Design.**

- **Logging.** `main()` replaces `logging.basicConfig(...)` with
  `configure_logging(config.REFRESHER_LOG_FILE, config.LOG_LEVEL, max_bytes=5_000_000, backups=3)`
  followed by `install_event_handlers()` — the same pair the bot and admin
  run (V261-6), so the refresher's ERROR lines become `error` events. The
  console handler `configure_logging` already installs is what keeps
  `docker compose logs refresher` working (it is how the bot's console reaches
  `docker logs` today); no second stream handler is added, which would print
  every line twice. `config.LOG_DIR` already exists (`config.py:71`).
- **`refresher.job`**, one per step per cycle, in `_run_steps`:
  - `job` = the step function's name without its `_step` suffix
    (`quote`, `fx`, `fx_snap`, `benchmarks`, `snapshot`; a callable without
    the suffix keeps its name, one without `__name__` uses its type name);
  - `duration_s` = `time.monotonic()` around the step, rounded to 3 dp;
  - `outcome` = `"ok"`, or `"error"` when the step raised (the existing
    swallow and `report.error` handling is unchanged);
  - `items` = growth of `len(quotes_ok) + len(quotes_missed) + len(snapshots_written)`
    across that step (index `## Handoff`), floored at 0 (`quote_step` and
    `snapshot_step` reassign those tuples).
- **Volume.** A cycle runs at the session cadence or when the queue has
  work; five events per cycle at a 30-60 s cadence is a few thousand lines a
  weekday, inside the spec's 1-3 MB estimate. Weekends write nothing (the
  writer's rule).
- `events.emit` never raises outside strict mode; the emit sits after the
  step's `try`, so a strict-mode `EventCatalogueError` in a test is not
  swallowed by the step guard.

- [ ] **Step 1: Write the failing tests** — `tests/refresher/test_refresher_events.py`

```python
"""v261: the refresher writes logs/refresher.log (plus the console docker logs reads),
installs the event handlers, and emits one `refresher.job` per step per cycle."""
import itertools
import logging
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from types import SimpleNamespace

import pytest

from swingbot.core.infra import event_catalogue, events
from swingbot.refresher import __main__ as entry
from swingbot.refresher import benchmarks, loop, quotes, snapshot_job
from swingbot.refresher.symbols import SymbolSet

REGULAR = datetime(2026, 10, 28, 15, 0, tzinfo=timezone.utc)


@pytest.fixture
def emitted(monkeypatch):
    """(name, fields) per emit, in order; a catalogue problem fails the test."""
    seen = []

    def fake(name, **fields):
        assert event_catalogue.problem(name, fields) is None, event_catalogue.problem(name, fields)
        seen.append((name, fields))

    monkeypatch.setattr(events, "emit", fake)
    return seen


# --- logging ------------------------------------------------------------------

@pytest.fixture
def ran_main(monkeypatch, tmp_path, restore_root_logging):
    log_file = tmp_path / "refresher.log"
    monkeypatch.setattr(entry.config, "REFRESHER_LOG_FILE", str(log_file))
    monkeypatch.setattr(entry.config, "LOG_LEVEL", "INFO")
    got = []
    monkeypatch.setattr(entry.loop, "run_forever", got.append)
    assert entry.main() == 0
    return SimpleNamespace(root=restore_root_logging, log_file=log_file, got=got)


def _file_handlers(root, path):
    return [h for h in root.handlers
            if isinstance(h, RotatingFileHandler) and h.baseFilename == str(path)]


def test_main_writes_refresher_log_with_5mb_by_3_rotation(ran_main):
    [handler] = _file_handlers(ran_main.root, ran_main.log_file)
    assert (handler.maxBytes, handler.backupCount) == (5_000_000, 3)


def test_main_keeps_a_console_handler_for_docker_logs(ran_main):
    consoles = [h for h in ran_main.root.handlers
                if type(h) is logging.StreamHandler]
    assert len(consoles) == 1


def test_a_refresher_line_reaches_the_file(ran_main):
    logging.getLogger("swingbot.refresher.loop").info("refresher marker v261")
    for handler in ran_main.root.handlers:
        handler.flush()
    assert "refresher marker v261" in ran_main.log_file.read_text(encoding="utf-8")


def test_main_installs_the_event_handlers(ran_main):
    assert any(getattr(h, "_swingbot_events", False) for h in ran_main.root.handlers)


def test_running_main_twice_leaves_one_file_handler(ran_main):
    entry.main()
    assert len(_file_handlers(ran_main.root, ran_main.log_file)) == 1
    assert sum(getattr(h, "_swingbot_events", False) for h in ran_main.root.handlers) == 1


def test_main_still_hands_the_loop_a_stop_event(ran_main):
    import threading
    assert isinstance(ran_main.got[0], threading.Event)


# --- refresher.job ------------------------------------------------------------

def _ctx(report=None):
    return loop.CycleContext(now=REGULAR, session="regular", symbols=SymbolSet((), ()),
                             queued_quotes=[], queued_snapshots=[], scan_running=False,
                             report=report or loop.CycleReport("regular", 30.0))


@pytest.fixture
def ticking(monkeypatch):
    """time.monotonic as seen by loop.py: 10.0, 12.5, 20.0, 21.0, ..."""
    ticks = itertools.chain([10.0, 12.5, 20.0, 21.0, 30.0, 30.25], itertools.count(100.0))
    monkeypatch.setattr(loop.time, "monotonic", lambda: next(ticks))


def _job(job, duration_s, outcome, items):
    return ("refresher.job", {"job": job, "duration_s": duration_s,
                              "outcome": outcome, "items": items})


def test_a_quote_step_is_one_ok_event_with_its_items(emitted, ticking, monkeypatch):
    def quote_step(ctx):
        ctx.report.quotes_ok, ctx.report.quotes_missed = ("A", "B"), ("C",)
    monkeypatch.setattr(loop, "STEPS", [quote_step])
    loop._run_steps(_ctx())
    assert emitted == [_job("quote", 2.5, "ok", 3)]


def test_a_failing_step_is_an_error_event_and_the_next_step_still_reports(emitted, ticking,
                                                                          monkeypatch):
    def fx_step(ctx):
        raise RuntimeError("provider down")

    def snapshot_step(ctx):
        ctx.report.snapshots_written = ("risk",)
    monkeypatch.setattr(loop, "STEPS", [fx_step, snapshot_step])
    ctx = _ctx()
    loop._run_steps(ctx)
    assert emitted == [_job("fx", 2.5, "error", 0), _job("snapshot", 1.0, "ok", 1)]
    assert ctx.report.error == "RuntimeError: provider down"


def test_items_count_only_the_growth_across_the_step(emitted, ticking, monkeypatch):
    report = loop.CycleReport("regular", 30.0, quotes_ok=("X", "Y"))

    def snapshot_step(ctx):
        ctx.report.snapshots_written = ("risk", "equity")
    monkeypatch.setattr(loop, "STEPS", [snapshot_step])
    loop._run_steps(_ctx(report))
    assert emitted[0][1]["items"] == 2


def test_a_step_that_shrinks_the_report_counts_zero_items(emitted, ticking, monkeypatch):
    report = loop.CycleReport("regular", 30.0, quotes_ok=("X", "Y", "Z"))

    def quote_step(ctx):
        ctx.report.quotes_ok = ("X",)
    monkeypatch.setattr(loop, "STEPS", [quote_step])
    loop._run_steps(_ctx(report))
    assert emitted[0][1]["items"] == 0


def test_one_event_per_step_in_step_order(emitted, monkeypatch):
    steps = [lambda ctx: None, lambda ctx: None, lambda ctx: None]
    monkeypatch.setattr(loop, "STEPS", steps)
    loop._run_steps(_ctx())
    assert len(emitted) == 3 and all(name == "refresher.job" for name, _ in emitted)
    assert all(fields["duration_s"] >= 0 for _, fields in emitted)


@pytest.mark.parametrize("step, name", [
    (quotes.quote_step, "quote"),
    (quotes.fx_step, "fx"),
    (quotes.fx_snap_step, "fx_snap"),
    (benchmarks.benchmarks_step, "benchmarks"),
    (snapshot_job.snapshot_step, "snapshot"),
    ([].append, "append"),
])
def test_job_names_drop_the_step_suffix(step, name):
    assert loop._job_name(step) == name


def test_a_callable_without_a_name_uses_its_type_name():
    class Step:
        def __call__(self, ctx):
            return None
    assert loop._job_name(Step()) == "Step"


def test_every_production_step_has_a_job_name():
    assert [loop._job_name(s) for s in loop.STEPS] == [
        "quote", "fx", "fx_snap", "benchmarks", "snapshot"]
```

- [ ] **Step 2: Update the existing main test** — `tests/refresher/test_loop.py:143-146`

`main` now configures root logging; isolate it the way the new tests do:

```python
def test_main_runs_the_loop_with_a_stop_event(monkeypatch, tmp_path, restore_root_logging):
    monkeypatch.setattr(entry.config, "REFRESHER_LOG_FILE", str(tmp_path / "refresher.log"))
    got = []
    monkeypatch.setattr(entry.loop, "run_forever", got.append)
    assert entry.main() == 0 and isinstance(got[0], threading.Event)
```

- [ ] **Step 3: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/refresher/test_refresher_events.py`
Expected: FAIL — the logging tests find no `RotatingFileHandler` for the tmp file (and `AttributeError: ... has no attribute 'REFRESHER_LOG_FILE'` only if V261-1 has not landed: stop and land it first); the job tests see `emitted == []`; `_job_name` raises `AttributeError`.

- [ ] **Step 4: Implement `swingbot/refresher/__main__.py`**

Imports: drop `import logging` (no other use); add
`from swingbot.core.infra.event_handlers import install_event_handlers` and
`from swingbot.core.infra.logsetup import configure_logging`. Replace the
`logging.basicConfig(...)` statement with:

```python
    # v261: logs/refresher.log (5 MB x 3) for the admin Logs page, the console
    # handler docker logs reads, and the error/ratelimit event handlers.
    configure_logging(config.REFRESHER_LOG_FILE, config.LOG_LEVEL,
                      max_bytes=5_000_000, backups=3)
    install_event_handlers()
```

Module docstring gains one line: logs go to `logs/refresher.log` and the console.

- [ ] **Step 5: Implement in `swingbot/refresher/loop.py`**

Import `from swingbot.core.infra import events` (after the `swingbot.core.db`
imports). Above `_run_steps`:

- `_items(report: CycleReport) -> int`: `len(report.quotes_ok) + len(report.quotes_missed) + len(report.snapshots_written)`.
- `_job_name(step) -> str`: `name = getattr(step, "__name__", None) or type(step).__name__`; return `name[: -len("_step")]` when it ends with `_step`, else `name`.
- `_emit_job(step, started: float, items_before: int, outcome: str, report: CycleReport) -> None`: `events.emit("refresher.job", job=_job_name(step), duration_s=round(time.monotonic() - started, 3), outcome=outcome, items=max(0, _items(report) - items_before))`. Docstring: one event per step per cycle (v261), items = growth across the step.

`_run_steps` becomes:

```python
def _run_steps(ctx: CycleContext) -> None:
    for step in list(STEPS):
        started, before, outcome = time.monotonic(), _items(ctx.report), "ok"
        try:
            step(ctx)
        except Exception as exc:  # noqa: BLE001 - one step never stops the others
            outcome = "error"
            if ctx.report.error is None:
                ctx.report.error = _describe(exc)
            swallowed(log, "ops.refresher.step", exc, level=logging.WARNING)
        _emit_job(step, started, before, outcome, ctx.report)
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/refresher/test_refresher_events.py`
Expected: PASS (19 passed).

Run: `python scripts/dev/testrun.py suite refresher`
Expected: `0 failed` — `test_loop.py`'s steps (`seen.append`, `ran.append`, a raising `bad`) now emit complete `refresher.job` events under the strict sandbox.

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: PASS (no new handler; the untagged count unchanged).

Run: `python -m radon cc -s -n C swingbot/refresher/loop.py swingbot/refresher/__main__.py`
Expected: no output.

- [ ] **Step 7: Commit**

```bash
git add swingbot/refresher/__main__.py swingbot/refresher/loop.py tests/refresher/test_loop.py tests/refresher/test_refresher_events.py
git commit -m "feat(v261): refresher log file, event handlers and refresher.job events"
```


# Phase 2 — Host-side events

### Task V261-14: Host CLI `emit_event.py` and backup scripts

**Model:** sonnet — a stdlib-only CLI over the existing writer plus exit traps in two production cron scripts that must never start failing.

**Files:**
- Create: `scripts/ops/emit_event.py`
- Modify: `scripts/ops/pitr_backup.sh` (after `cd`, l.8-9: start stamp, exit trap)
- Modify: `scripts/ops/backup_db.sh` (after `cd`, l.13: start stamp; the existing `trap 'rm -f "$TMP"' EXIT` at l.21 becomes one exit function)
- Create: `tests/scripts/test_emit_event.py` (suite `tooling`)

**Interfaces:**
- Consumes: `events.record(name, fields, *, container, events_dir, now=None, scan_id=None) -> bool` (V261-2/V261-3: never reads `EVENTS_ENABLED`, writes into `events_dir`, weekend NY date returns `False`, catalogue problems raise only in strict mode and otherwise write `"uncatalogued": true`); `events._clock`, `events.set_strict` (V261-2/V261-3); catalogue row `backup.job` → `job`, `duration_s`, `outcome`.
- Produces: CLI `python3 scripts/ops/emit_event.py NAME --container C [--events-dir DIR] [--env-file FILE] key=value ...` (index ledger). Module functions used by its tests: `parse_value(text: str) -> object`, `parse_fields(pairs: list[str]) -> dict` (raises `ValueError` on a bad pair), `events_enabled(env_file: str) -> bool`, `main(argv: list[str] | None = None) -> int`.

**Design.**

- **Host `python3`, stdlib only.** The backup scripts run on the VM host
  without the repo venv (`pitr_backup.sh:18`). The CLI puts the repo root
  (`Path(__file__).resolve().parents[2]`) at the front of `sys.path` and
  imports only `swingbot.core.infra.events`, whose module-level imports are
  stdlib plus three leaf modules (index `## Architecture`); `swingbot.config`
  is never imported. The VM has system tz data, so `zoneinfo` needs no
  `tzdata` package there.
- **Writes through `events.record`**, not `emit`: `container` is the
  `--container` value (the scripts pass `host`, so production rows are never
  `local`), `events_dir` defaults to `<repo>/logs/events` — the same host
  directory the containers write through the `./logs:/app/logs` bind mount
  (`docker-compose.yml:141,207,270`). All containers run as root (no `USER`
  in the `Dockerfile`), as does the cron, so a day file the host creates
  first stays appendable by the containers.
- **Off switch.** `record` never reads `EVENTS_ENABLED`, and the CLI cannot
  load `swingbot.config`, so it reads the switch from the `.env` file itself
  (`--env-file`, default `<repo>/.env`): the last
  `EVENTS_ENABLED=<value>` line wins, quotes stripped, on only when the value
  lower-cases to `true` (the config's checkbox cast,
  `str(v).lower() == "true"`); a missing file or a missing key means on (the
  field's default). The CLI never prints `.env` content.
- **Values.** `key=value` splits at the first `=`. A value that parses as
  JSON keeps its type (`12` → int, `1.5` → float, `true`, `null`, `"12"` →
  the string `12`); anything else is the raw string (`ok`). Keys match
  `^[a-z_][a-z0-9_]*$`.
- **Exit codes.** Bad arguments (missing `--container`, a pair without `=`,
  a bad key) exit 2 through argparse. Otherwise `0` always — a weekend day,
  the off switch and a swallowed write failure included: an event can never
  fail a backup. Strict mode is pytest-only, so a catalogue problem writes
  `"uncatalogued": true` from the CLI.
- **Scripts.** Each script stamps `JOB_STARTED="$(date +%s)"` right after
  its `cd`, and an `EXIT` trap function emits one `backup.job` with
  `job=pitr_backup` / `job=backup_db`, `duration_s` in whole seconds and
  `outcome=ok` when the exit status is 0, else `error`. The call ends in
  `>/dev/null 2>&1 || true`; bash keeps the script's own exit status after
  an `EXIT` trap that does not call `exit`, so cron's verdict is unchanged.
  `pitr_backup.sh` keeps its `ERR` trap. `backup_db.sh` folds its
  `rm -f "$TMP"` into the same exit function (one `EXIT` trap per script,
  a second `trap ... EXIT` would replace the first), set where the old trap
  was, after `TMP` is defined. Weekend runs write nothing (the writer's
  rule; v264/v265 read the job's own log line instead).

- [ ] **Step 1: Write the failing tests** — `tests/scripts/test_emit_event.py`

```python
"""v261: the host-side event CLI the backup scripts call, and the scripts' exit traps.

The CLI runs under the VM's host python3 without the repo venv: stdlib only."""
import datetime as dt
import importlib.util
import json
import pathlib
import subprocess
import sys

import pytest

from swingbot.core.infra import events

REPO = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ops" / "emit_event.py"
_SPEC = importlib.util.spec_from_file_location("emit_event", SCRIPT)
emit_event = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(emit_event)

WEDNESDAY = dt.datetime(2026, 12, 2, 8, 0, tzinfo=dt.timezone.utc)   # Wed 03:00 NY
SATURDAY = dt.datetime(2026, 12, 5, 15, 0, tzinfo=dt.timezone.utc)


@pytest.fixture
def run(tmp_path, monkeypatch):
    """main() against tmp dirs; returns (exit code, parsed lines of the day file)."""
    events_dir, env_file = tmp_path / "events", tmp_path / ".env"

    def _run(*args, now=WEDNESDAY, env=None):
        if env is not None:
            env_file.write_text(env, encoding="utf-8")
        monkeypatch.setattr(events, "_clock", lambda: now)
        code = emit_event.main([*args, "--events-dir", str(events_dir),
                                "--env-file", str(env_file)])
        day = events_dir / events.file_name(events.ny_date(now))
        lines = day.read_text(encoding="utf-8").splitlines() if day.exists() else []
        return code, [json.loads(line) for line in lines]
    return _run


BACKUP = ("backup.job", "--container", "host", "job=pitr_backup", "duration_s=12", "outcome=ok")


def test_a_backup_job_line_with_typed_values(run):
    code, [line] = run(*BACKUP)
    assert code == 0
    assert (line["event"], line["container"], line["scan_id"]) == ("backup.job", "host", None)
    assert (line["job"], line["duration_s"], line["outcome"]) == ("pitr_backup", 12, "ok")
    assert "uncatalogued" not in line


def test_the_line_lands_in_the_new_york_date_file(run, tmp_path):
    run(*BACKUP)
    assert [p.name for p in (tmp_path / "events").iterdir()] == ["events-2026-12-02.jsonl"]


def test_a_weekend_writes_nothing_and_still_exits_0(run):
    assert run(*BACKUP, now=SATURDAY) == (0, [])


@pytest.mark.parametrize("env, writes", [
    (None, True),                                   # no .env: the field's default (on)
    ("LOG_LEVEL=INFO\n", True),                     # key absent: on
    ("EVENTS_ENABLED=true\n", True),
    ("EVENTS_ENABLED=false\n", False),
    ("EVENTS_ENABLED='False'\n", False),
    ('EVENTS_ENABLED="TRUE"\n', True),
    ("EVENTS_ENABLED=true\nEVENTS_ENABLED=false\n", False),   # the last line wins
    ("# EVENTS_ENABLED=false\n", True),             # a comment is not a setting
])
def test_the_env_off_switch(run, env, writes):
    code, lines = run(*BACKUP, env=env)
    assert code == 0 and bool(lines) is writes


def test_an_uncatalogued_name_is_written_flagged_outside_strict_mode(run):
    events.set_strict(False)        # the CLI never runs strict; the sandbox resets it
    code, [line] = run("backup.jobs", "--container", "host", "job=x")
    assert code == 0 and line["uncatalogued"] is True


def test_a_failed_write_is_swallowed_and_exits_0(tmp_path, monkeypatch):
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setattr(events, "_clock", lambda: WEDNESDAY)
    code = emit_event.main([*BACKUP, "--events-dir", str(blocker / "events"),
                            "--env-file", str(tmp_path / "none")])
    assert code == 0


@pytest.mark.parametrize("text, value", [
    ("12", 12), ("1.5", 1.5), ("true", True), ("null", None),
    ("ok", "ok"), ('"12"', "12"), ("a=b", "a=b"), ("", ""),
])
def test_parse_value(text, value):
    assert emit_event.parse_value(text) == value
    assert type(emit_event.parse_value(text)) is type(value)


def test_parse_fields_splits_at_the_first_equals():
    assert emit_event.parse_fields(["msg=a=b", "n=3"]) == {"msg": "a=b", "n": 3}


@pytest.mark.parametrize("pair", ["novalue", "=1", "Bad-Key=1", "9x=1"])
def test_parse_fields_rejects_a_bad_pair(pair):
    with pytest.raises(ValueError):
        emit_event.parse_fields([pair])


@pytest.mark.parametrize("argv", [
    ["backup.job", "job=x"],                                  # no --container
    ["backup.job", "--container", "host", "novalue"],
    [],
])
def test_bad_arguments_exit_2(argv):
    with pytest.raises(SystemExit) as raised:
        emit_event.main(argv)
    assert raised.value.code == 2


def test_the_help_names_the_container_flag(capsys):
    with pytest.raises(SystemExit):
        emit_event.main(["--help"])
    assert "--container" in capsys.readouterr().out


@pytest.mark.skipif(sys.platform != "linux", reason="host python3 + system tz data: the VM's case")
def test_it_runs_under_python_without_site_packages(tmp_path):
    """-S: no site-packages at all, as on the VM host -- so no third-party import."""
    out = subprocess.run(
        [sys.executable, "-S", str(SCRIPT), *BACKUP, "--events-dir", str(tmp_path),
         "--env-file", str(tmp_path / "none")],
        capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert out.stderr == ""
    for path in tmp_path.glob("events-*.jsonl"):
        assert json.loads(path.read_text(encoding="utf-8").splitlines()[0])["event"] == "backup.job"


# --- the backup scripts -------------------------------------------------------

OPS = REPO / "scripts" / "ops"


@pytest.mark.parametrize("name, job", [("pitr_backup.sh", "pitr_backup"),
                                       ("backup_db.sh", "backup_db")])
def test_each_backup_script_emits_its_job_at_exit(name, job):
    text = (OPS / name).read_text(encoding="utf-8")
    assert 'JOB_STARTED="$(date +%s)"' in text
    assert f"python3 scripts/ops/emit_event.py backup.job --container host job={job}" in text
    assert ">/dev/null 2>&1 || true" in text
    assert text.count("EXIT") == 1, "one EXIT trap per script: a second replaces the first"
    assert text.index('cd "$(dirname "$0")/../.."') < text.index("JOB_STARTED=")


def test_backup_db_still_removes_its_partial_file_at_exit():
    text = (OPS / "backup_db.sh").read_text(encoding="utf-8")
    assert "trap 'rm -f \"$TMP\"' EXIT" not in text
    func = text[text.index("on_exit()"):text.index("trap on_exit EXIT")]
    assert 'rm -f "$TMP"' in func and "local rc=$?" in func
    assert text.index('TMP="${OUT}.partial"') < text.index("trap on_exit EXIT")


def test_pitr_backup_keeps_its_err_trap():
    text = (OPS / "pitr_backup.sh").read_text(encoding="utf-8")
    assert "pitr_backup FAILED (line $LINENO)" in text and "ERR" in text


@pytest.mark.skipif(sys.platform != "linux", reason="bash -n on the CI runner")
@pytest.mark.parametrize("name", ["pitr_backup.sh", "backup_db.sh"])
def test_the_scripts_still_parse(name):
    assert subprocess.run(["bash", "-n", str(OPS / name)]).returncode == 0
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_emit_event.py`
Expected: FAIL — collection error, `FileNotFoundError` for `scripts/ops/emit_event.py`.

- [ ] **Step 3: Create `scripts/ops/emit_event.py`**

Shebang `#!/usr/bin/env python3`; docstring: usage line from **Produces**,
called by the backup scripts under host `python3`, stdlib only, exits 0
whenever the arguments parse. Module layout:

- `REPO = Path(__file__).resolve().parents[2]`; insert `str(REPO)` at
  `sys.path[0]` when absent; then `from swingbot.core.infra import events`
  (`# noqa: E402`). `KEY_RE = re.compile(r"^[a-z_][a-z0-9_]*$")`;
  `_SWITCH_RE = re.compile(r"^\s*EVENTS_ENABLED\s*=\s*(.*?)\s*$")`.
- `parse_value(text)`: `json.loads(text)`, falling back to `text` on
  `ValueError` (`json.JSONDecodeError` is one).
- `parse_fields(pairs)`: `key, sep, raw = pair.partition("=")`; no `sep` or
  a key failing `KEY_RE` → `ValueError(f"expected key=value, got {pair!r}")`;
  `fields[key] = parse_value(raw)`.
- `events_enabled(env_file)`: `OSError` on open → `True`; for each line
  (comments start with `#` after optional spaces and never match
  `_SWITCH_RE`) keep the last match; no match → `True`; else
  `value.strip("'\"").lower() == "true"`.
- `_parser()`: `argparse.ArgumentParser(description=...)` with positional
  `name`, required `--container` (help: `bot, admin, refresher, or host for
  cron scripts on the VM`), `--events-dir` (default
  `str(REPO / "logs" / "events")`), `--env-file` (default `str(REPO / ".env")`),
  and `fields` (`nargs="*"`, metavar `key=value`).
- `main(argv=None)`: parse; `parse_fields` inside `try`/`except ValueError
  as exc: parser.error(str(exc))` (exit 2); return `0` when
  `events_enabled(args.env_file)` is false; else
  `events.record(args.name, fields, container=args.container, events_dir=args.events_dir)`
  and return `0`. No `except Exception`: `record` already swallows write
  failures (tag `infra.events.emit`).
- `if __name__ == "__main__": raise SystemExit(main())`.

- [ ] **Step 4: Add the exit trap to `scripts/ops/pitr_backup.sh`**

After the existing `trap '...' ERR` line (l.9), insert:

```bash

# v261: one backup.job event at exit (ok or error). Never fails the backup;
# bash keeps the script's own exit status after this trap.
JOB_STARTED="$(date +%s)"
emit_job_event() {
  local rc=$?
  local outcome=ok
  [ "$rc" -eq 0 ] || outcome=error
  python3 scripts/ops/emit_event.py backup.job --container host job=pitr_backup \
    "duration_s=$(( $(date +%s) - JOB_STARTED ))" "outcome=$outcome" >/dev/null 2>&1 || true
}
trap emit_job_event EXIT
```

The header comment gains: `Emits a backup.job event at exit (v261).`

- [ ] **Step 5: Fold the trap in `scripts/ops/backup_db.sh`**

After `cd "$(dirname "$0")/../.."` (l.13) add
`JOB_STARTED="$(date +%s)"   # v261: backup.job duration`. Replace
`trap 'rm -f "$TMP"' EXIT` (l.21) with:

```bash
# One exit trap (a second would replace it): drop the partial dump, then emit
# one backup.job event (v261). Never fails the backup; bash keeps its status.
on_exit() {
  local rc=$?
  local outcome=ok
  rm -f "$TMP"
  [ "$rc" -eq 0 ] || outcome=error
  python3 scripts/ops/emit_event.py backup.job --container host job=backup_db \
    "duration_s=$(( $(date +%s) - JOB_STARTED ))" "outcome=$outcome" >/dev/null 2>&1 || true
}
trap on_exit EXIT
```

Save both scripts with LF line endings (`test_it_uses_lf_line_endings`,
`test_strict_mode_and_lf`).

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_emit_event.py`
Expected: PASS on Windows (34 passed, 3 skipped); on Linux CI 37 passed.

Run: `python scripts/dev/testrun.py file tests/scripts/test_backup_db.py`
Expected: PASS (the dump still precedes the `-s` check and the prune).

Run: `python scripts/dev/testrun.py file tests/scripts/test_pitr_crons.py`
Expected: PASS.

Run: `python -m radon cc -s -n C scripts/ops/emit_event.py`
Expected: no output.

- [ ] **Step 7: Commit**

```bash
git add scripts/ops/emit_event.py scripts/ops/pitr_backup.sh scripts/ops/backup_db.sh tests/scripts/test_emit_event.py
git commit -m "feat(v261): host emit_event CLI; backup scripts emit backup.job at exit"
```

