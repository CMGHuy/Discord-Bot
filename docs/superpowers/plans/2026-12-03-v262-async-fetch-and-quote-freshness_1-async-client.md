# v262 — Async fetch path and quote freshness, part 1: profile, config, shadow asker, async Alpaca bars

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v262-async-fetch-and-quote-freshness-design.md](../specs/2026-12-02-v262-async-fetch-and-quote-freshness-design.md)
**Index:** [2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md](2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Contracts`, `## Parallelisation`, `## Handoff` and the task ledger live there; every task below implicitly includes the Global Constraints.

This part covers V262-1..V262-4b: the phase profile that tells us which
crawl sub-calls actually spawn a process, the four config keys with the
`shadow`/`on` refusal and the `httpx[http2]` dependency, the tier-5
`Asker.SCAN_SHADOW`, and the async Alpaca client (`alpaca_async.py`): its
gated request path (V262-4) and paginated daily bars (V262-4b). The client's
snapshots task, V262-5, lives in part 1b
(`2026-12-03-v262-async-fetch-and-quote-freshness_1b-async-snapshots.md`),
because this file would otherwise pass the 1500-line cap. Nothing in this
part is wired into the scan yet; parts 2 and 3 consume these contracts.

Cross-plan prerequisite for V262-4, V262-4b and V262-5: **V261-8** (`swingbot/core/marketdata/call_events.py`
with `emit_call` / `outcome_of` / `http_status`). Before starting any of them
run `git grep -n "def emit_call" -- swingbot/core/marketdata/call_events.py`;
no hit means V261-8 is not merged yet, so stop and report it.

# Phase 1 — Measure and configure

### Task V262-1: Profile crawl, live-price and enrichment phases (which calls spawn)

**Model:** sonnet — a standalone measurement script with pure, unit-tested summarisers; no shared contract.

**Why:** the spec attributes the 46 s crawl to process spawn, but `_crawl_latest_data` is cache-first (v47), so a fully cached crawl may never reach `fetch._run_bounded` (index `## Handoff` item 3). This task measures, per phase, every `_run_bounded` call (by worker function, count, seconds) and the top cumulative functions, and records the split in the spec's `## Results` before any task claims a crawl saving.

**Files:**
- Create: `scripts/dev/profile_scan_phases.py`
- Create: `tests/dev/test_profile_scan_phases.py` (`tests/dev/` is already in suite `dev-setup`, `tests/suites.toml:117-119`; no suite change)
- Modify: `docs/superpowers/specs/2026-12-02-v262-async-fetch-and-quote-freshness-design.md` (`## Results`, a new `### V262-1 phase profile` subsection)

**Interfaces:**
- Consumes (all exist): `fetch._crawl_latest_data(tickers, progress=None) -> dict`, `fetch._fetch_live_prices(tickers, progress=None) -> dict`, `fetch._daily_frame_for(symbol)`, `fetch._sector_etfs_for_tickers(tickers) -> (sector_of, needed)`, `fetch._fetch_frames(symbols) -> dict`, `fetch._run_bounded(fn, args, timeout_seconds, label)`, `scan_run._scan_tickers() -> list`, `rs_factors.relative_return(df, spy_df)` (`swingbot/core/edge/factors.py`), `market_context.attach(df, *, spy_df)`, `regime2.regime_series(spy_df)`.
- Produces: `summarize_profile(stats: pstats.Stats, *, top: int = 25) -> dict` (`{"total_s", "functions", "top": [{"func", "ncalls", "tottime_s", "cumtime_s"}]}`), `bounded_summary(calls: list[tuple[str, str, float]]) -> dict` (`{phase: {worker: {"calls", "seconds"}}}`), `run_phases(phases: dict[str, Callable[[], object]], tally: BoundedTally, *, top: int = 25) -> dict`. Results only; no runtime consumer.

**Not-a-scan rules (the script must keep them):** no alerts, no analysis, no plan or journal writes. The RS step computes `relative_return` per frame directly instead of `refresh_rs_cache` (which writes `data/rs_cache.json`). The crawl and the live-price phase do write the live `market_data/` cache and take budget tokens exactly as a scan would; that is the measured cost.

- [ ] **Step 1: Write the failing tests** — `tests/dev/test_profile_scan_phases.py`

```python
"""v262 V262-1: the phase profiler's pure helpers. The real run against a
watchlist is the task's measurement step, never a unit test."""
from __future__ import annotations

import cProfile
import pathlib
import pstats
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "dev"))
import profile_scan_phases as p  # noqa: E402


def _inner(n):
    return sum(i * i for i in range(n))


def _busy():
    return [_inner(2000) for _ in range(20)]


def _stats():
    prof = cProfile.Profile()
    prof.runcall(_busy)
    return pstats.Stats(prof)


def test_summarize_profile_sorts_by_cumulative_time_and_caps_at_top():
    out = p.summarize_profile(_stats(), top=3)
    assert set(out) == {"total_s", "functions", "top"}
    assert len(out["top"]) == 3 and out["functions"] >= 3
    cums = [row["cumtime_s"] for row in out["top"]]
    assert cums == sorted(cums, reverse=True)
    assert set(out["top"][0]) == {"func", "ncalls", "tottime_s", "cumtime_s"}


def test_summarize_profile_names_functions_by_file_line_and_name():
    out = p.summarize_profile(_stats(), top=50)
    names = [row["func"] for row in out["top"]]
    assert any(n.endswith("(_inner)") and "test_profile_scan_phases.py:" in n for n in names)
    inner = next(row for row in out["top"] if row["func"].endswith("(_inner)"))
    assert inner["ncalls"] == 20


def test_bounded_summary_groups_by_phase_and_worker():
    calls = [("crawl", "_timed_daily_batch", 1.5), ("crawl", "_timed_daily_batch", 0.5),
             ("crawl", "_delta_provider_worker", 2.0), ("live_prices", "_price_batch_with_sources", 3.25)]
    assert p.bounded_summary(calls) == {
        "crawl": {"_timed_daily_batch": {"calls": 2, "seconds": 2.0},
                  "_delta_provider_worker": {"calls": 1, "seconds": 2.0}},
        "live_prices": {"_price_batch_with_sources": {"calls": 1, "seconds": 3.25}},
    }


def test_bounded_summary_of_nothing_is_empty():
    assert p.bounded_summary([]) == {}


def _inline_bounded(fn, args, timeout_seconds, label):
    return fn(*args)


def _worker(x):
    return x * 2


def test_run_phases_attributes_each_bounded_call_to_its_phase(monkeypatch):
    from swingbot.core.scanning import fetch

    monkeypatch.setattr(fetch, "_run_bounded", _inline_bounded)
    phases = {
        "crawl": lambda: fetch._run_bounded(_worker, (1,), 5, "crawl chunk"),
        "live_prices": lambda: [fetch._run_bounded(_worker, (i,), 5, "prices") for i in range(2)],
        "enrichment": lambda: None,
    }
    out = p.run_phases(phases, p.BoundedTally())
    assert list(out["phases_s"]) == ["crawl", "live_prices", "enrichment"]
    assert all(v >= 0 for v in out["phases_s"].values())
    assert out["bounded"]["crawl"]["_worker"]["calls"] == 1
    assert out["bounded"]["live_prices"]["_worker"]["calls"] == 2
    assert "enrichment" not in out["bounded"]
    assert set(out["profiles"]) == {"crawl", "live_prices", "enrichment"}
    assert out["errors"] == {}
    assert fetch._run_bounded is _inline_bounded     # uninstalled afterwards


def test_run_phases_records_a_failed_phase_and_restores_run_bounded(monkeypatch):
    from swingbot.core.scanning import fetch

    monkeypatch.setattr(fetch, "_run_bounded", _inline_bounded)

    def boom():
        raise RuntimeError("phase failed")

    out = p.run_phases({"crawl": boom, "live_prices": lambda: None}, p.BoundedTally())
    assert out["errors"] == {"crawl": "RuntimeError: phase failed"}
    assert set(out["phases_s"]) == {"crawl", "live_prices"}
    assert fetch._run_bounded is _inline_bounded
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_profile_scan_phases.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'profile_scan_phases'`.

- [ ] **Step 3: Write the script** — `scripts/dev/profile_scan_phases.py`

```python
"""v262 V262-1: where the scan's non-analysis phases spend their time.

Runs the crawl, live-price and enrichment phases of one scan over the
watchlist -- no analysis, no alerts, no plan writes -- and writes one JSON
report: wall seconds per phase, every fetch._run_bounded call grouped by
phase and worker function (count, seconds; each one is a spawned process),
enrichment sub-step seconds, and the top cumulative functions per phase.

    python scripts/dev/profile_scan_phases.py [--tickers AAPL,MSFT] [--top 25] [--out PATH]

Production (pipes the script; the container's working directory has the
package on sys.path, so this file never relies on __file__):

    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - --out /app/logs/v262_profile.json" < scripts/dev/profile_scan_phases.py

The crawl and the live-price phase write the live market_data/ cache and take
budget tokens exactly as a scan does. The RS step computes relative_return
directly instead of refresh_rs_cache, which would write data/rs_cache.json.
"""
from __future__ import annotations

import argparse
import cProfile
import json
import os
import pstats
import time
from collections import defaultdict
from datetime import datetime, timezone


def _short(path: str) -> str:
    norm = path.replace("\\", "/")
    for marker in ("/swingbot/", "/site-packages/"):
        if marker in norm:
            return marker.strip("/") + "/" + norm.split(marker, 1)[1]
    return os.path.basename(norm)


def summarize_profile(stats: pstats.Stats, *, top: int = 25) -> dict:
    """Top `top` functions by cumulative time, ties broken by name."""
    rows = []
    for (path, line, name), (_cc, ncalls, tottime, cumtime, _callers) in stats.stats.items():
        rows.append({"func": f"{_short(path)}:{line}({name})", "ncalls": ncalls,
                     "tottime_s": round(tottime, 4), "cumtime_s": round(cumtime, 4)})
    rows.sort(key=lambda r: (-r["cumtime_s"], r["func"]))
    return {"total_s": round(stats.total_tt, 4), "functions": len(rows), "top": rows[:top]}


def bounded_summary(calls: list) -> dict:
    """{phase: {worker: {"calls", "seconds"}}} from (phase, worker, seconds)."""
    out: dict = defaultdict(dict)
    for phase, worker, seconds in calls:
        slot = out[phase].setdefault(worker, {"calls": 0, "seconds": 0.0})
        slot["calls"] += 1
        slot["seconds"] = round(slot["seconds"] + seconds, 4)
    return dict(out)


class BoundedTally:
    """Wraps fetch._run_bounded so every call is recorded under the phase
    that made it. install()/uninstall() swap the module attribute, which is
    what every caller inside fetch.py looks up at call time."""

    def __init__(self):
        self.calls: list = []
        self.phase = "unknown"
        self._real = None

    def install(self) -> None:
        from swingbot.core.scanning import fetch
        self._real = real = fetch._run_bounded

        def counted(fn, *args, **kwargs):
            started = time.perf_counter()
            try:
                return real(fn, *args, **kwargs)
            finally:
                worker = getattr(fn, "__name__", type(fn).__name__)
                self.calls.append((self.phase, worker, time.perf_counter() - started))

        fetch._run_bounded = counted

    def uninstall(self) -> None:
        from swingbot.core.scanning import fetch
        if self._real is not None:
            fetch._run_bounded, self._real = self._real, None


def run_phases(phases: dict, tally: BoundedTally, *, top: int = 25) -> dict:
    """Run each phase once, in order, under cProfile and the tally."""
    phases_s, profiles, errors = {}, {}, {}
    tally.install()
    try:
        for name, fn in phases.items():
            tally.phase = name
            prof = cProfile.Profile()
            started = time.perf_counter()
            try:
                prof.runcall(fn)
            except Exception as exc:          # a failed phase is a finding, not a crash
                errors[name] = f"{type(exc).__name__}: {exc}"
            phases_s[name] = round(time.perf_counter() - started, 3)
            profiles[name] = summarize_profile(pstats.Stats(prof), top=top)
    finally:
        tally.uninstall()
    return {"phases_s": phases_s, "bounded": bounded_summary(tally.calls),
            "profiles": profiles, "errors": errors}


def _timed(steps: dict, name: str, fn):
    started = time.perf_counter()
    try:
        return fn()
    finally:
        steps[name] = round(time.perf_counter() - started, 3)


def _enrichment(tickers: list, frames: dict, steps: dict) -> None:
    """The scan's enrichment phase minus its writes (scan_run.py:719-824)."""
    from swingbot import config
    from swingbot.core.edge import factors as rs_factors, regime2
    from swingbot.core.market import market_context
    from swingbot.core.scanning import fetch

    spy = frames.get(config.MARKET_REGIME_TICKER)
    if spy is None:
        spy = _timed(steps, "spy_frame", lambda: fetch._daily_frame_for(config.MARKET_REGIME_TICKER))
    if spy is None:
        steps["spy_missing"] = 1.0
        return
    _timed(steps, "rs_relative_returns",
           lambda: {s: rs_factors.relative_return(df, spy) for s, df in frames.items()})
    _, needed = _timed(steps, "sector_lookup", lambda: fetch._sector_etfs_for_tickers(tickers))
    if needed:
        _timed(steps, "sector_frames", lambda: fetch._fetch_frames(needed))
    live = {t: df for t, df in frames.items() if df is not None and not getattr(df, "empty", True)}
    _timed(steps, "market_context_attach",
           lambda: [market_context.attach(df, spy_df=spy) for df in live.values()])
    _timed(steps, "regime_series", lambda: regime2.regime_series(spy))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="v262 phase profiler")
    ap.add_argument("--tickers", default="", help="comma list; default = the scan's own tickers")
    ap.add_argument("--top", type=int, default=25)
    ap.add_argument("--out", default="")
    args = ap.parse_args(argv)

    from swingbot.core.scanning import fetch, scan_run
    tickers = [t for t in args.tickers.split(",") if t] or scan_run._scan_tickers()
    state: dict = {"frames": {}}
    steps: dict = {}
    phases = {
        "crawl": lambda: state.__setitem__("frames", fetch._crawl_latest_data(tickers)),
        "live_prices": lambda: fetch._fetch_live_prices(tickers),
        "enrichment": lambda: _enrichment(tickers, state["frames"], steps),
    }
    report = run_phases(phases, BoundedTally(), top=args.top)
    report.update(tickers=len(tickers), frames=len(state["frames"]), enrichment_steps=steps,
                  at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = args.out or os.path.join("logs", f"v262_profile_{stamp}.json")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)
    print(json.dumps({"out": out, "tickers": len(tickers), "phases_s": report["phases_s"],
                      "bounded": report["bounded"], "enrichment_steps": steps,
                      "errors": report["errors"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_profile_scan_phases.py`
Expected: PASS (6 passed). Then `python scripts/dev/complexity_gate.py` reports no new function at or above 15.

- [ ] **Step 5: Measure (controller, not the implementer subagent)**

This run fetches and writes the live `market_data/` cache like a scan, so it is **not** read-only production access. The controller asks the partner with `AskUserQuestion` (recommended option first: "Run it once on production now"; alternative: "Run it locally against the dev watchlist"). On approval:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - --out /app/logs/v262_profile.json" < scripts/dev/profile_scan_phases.py > .superpowers/v262-profile.json
```

Only the summary JSON prints, and it lands in the git-ignored `.superpowers/` folder. Local fallback: `python scripts/dev/profile_scan_phases.py --out .superpowers/v262-profile-local.json` (the dev watchlist; the worktree watchlist is 3 tickers, so pass `--tickers` with the production list when running from a worktree).

- [ ] **Step 6: Record the split in the spec's `## Results`**

Under `## Results`, keep the placeholder line `_Filled after the soak and each watchlist step._` and add this subsection below it, every value read from the JSON, none estimated:

```markdown
### V262-1 phase profile (<YYYY-MM-DD HH:MM> UTC, <production|local>, <N> tickers)

| Phase | Wall s | `_run_bounded` calls (worker: count, s) | Top cumulative function |
|---|---|---|---|
| crawl | <phases_s.crawl> | <bounded.crawl as "worker: n, s"; "none" when absent> | <profiles.crawl.top[0].func> |
| live_prices | <phases_s.live_prices> | <bounded.live_prices> | <profiles.live_prices.top[0].func> |
| enrichment | <phases_s.enrichment> | <bounded.enrichment> | <profiles.enrichment.top[0].func> |

Enrichment sub-steps (s): <enrichment_steps as "key: value", comma separated>.
Spawn claim: <one sentence -- the share of the crawl's wall time spent in `_run_bounded`, and whether a fully cached crawl spawns at all>.
```

- [ ] **Step 7: Commit**

```bash
git add scripts/dev/profile_scan_phases.py tests/dev/test_profile_scan_phases.py docs/superpowers/specs/2026-12-02-v262-async-fetch-and-quote-freshness-design.md
git commit -m "feat(dev): v262 phase profiler -- which crawl, live-price and enrichment calls spawn (V262-1)"
```

### Task V262-2: Config keys, async mode refusal, `httpx[http2]` dependency

**Model:** sonnet — four schema fields, one small pure module and a pinned dependency, all with direct tests.

**Files:**
- Modify: `swingbot/config.py` (four `Field` entries right after the `YF_BUDGET_PER_MINUTE` field, ~line 932; one `_MODE_VALUES` entry, ~line 1826)
- Modify: `.env.example` (a v262 block right after `YF_BUDGET_PER_MINUTE=60`, ~line 510)
- Modify: `requirements.txt` (two pins right after `alpaca-py==0.44.0`, line 26)
- Create: `swingbot/core/marketdata/async_mode.py`
- Create: `tests/test_config_v262_keys.py` (suite `config`, `tests/test_*.py`)
- Create: `tests/marketdata/test_async_mode.py` (suite `market-data`)

**Interfaces:**
- Consumes: `Field` (`swingbot/config.py:75`), `_MODE_VALUES` / `_cast_mode` (`config.py:1822-1858`), `config.MARKETDATA_LAYER` (exists).
- Produces (index `## Contracts`, V262-2):
  - `config.MARKETDATA_ASYNC: str` — select `off|shadow|on`, default `"off"`; `_MODE_VALUES["MARKETDATA_ASYNC"] = ("off", "shadow", "on")`.
  - `config.MARKETDATA_ASYNC_CONCURRENCY: int` — `type="number"`, default `"4"`, 1..8, step 1.
  - `config.QUOTE_STALE_SESSION_S: float` — `type="float"`, default `"60"`, 10..600. `config.QUOTE_STALE_EXTENDED_S: float` — `type="float"`, default `"300"`, 30..3600.
  - `swingbot.core.marketdata.async_mode.effective_mode() -> str` (`"off"|"shadow"|"on"`) and `reset_warned() -> None`.

**Behaviour of `effective_mode`:** reads `config.MARKETDATA_ASYNC` at call time (SIGHUP-safe). `off` or anything unknown answers `"off"`. `shadow`/`on` answer themselves only when `config.MARKETDATA_LAYER == "on"` (the shared budget is enforced only then, `budget.py:46,59-60`); otherwise one ERROR per `(mode, layer)` pair and `"off"`. An accepted mode clears the warned set, so a later regression logs again.

- [ ] **Step 1: Write the failing config test** — `tests/test_config_v262_keys.py`

```python
"""v262: the async fetch switch, its concurrency and the quote-staleness knobs."""
import pathlib
import re

import pytest

from swingbot import config

REPO = pathlib.Path(__file__).resolve().parents[1]

#: attr -> (type, default, min, max, options)
V262_FIELDS = {
    "MARKETDATA_ASYNC": ("select", "off", None, None, ["off", "shadow", "on"]),
    "MARKETDATA_ASYNC_CONCURRENCY": ("number", "4", 1, 8, []),
    "QUOTE_STALE_SESSION_S": ("float", "60", 10, 600, []),
    "QUOTE_STALE_EXTENDED_S": ("float", "300", 30, 3600, []),
}


def _field(attr):
    return next(f for f in config.FIELDS if f.attr == attr)


@pytest.mark.parametrize("attr", sorted(V262_FIELDS))
def test_field_is_a_hot_reloadable_excluded_data_sources_knob(attr):
    field = _field(attr)
    kind, default, lo, hi, options = V262_FIELDS[attr]
    assert (field.key, field.section, field.type, field.default) == (
        attr, "Data Sources", kind, default)
    assert (field.min, field.max) == (lo, hi)
    assert [value for value, _label in field.options] == options
    assert field.hot_reloadable is True
    assert field.search_class == "excluded"
    assert attr not in config.searchable_attrs()
    assert "v262" in field.help


def test_fields_sit_together_after_the_yfinance_budget():
    attrs = [f.attr for f in config.FIELDS]
    at = attrs.index("YF_BUDGET_PER_MINUTE")
    assert attrs[at + 1:at + 5] == list(V262_FIELDS)


def test_async_mode_is_a_validated_mode_select():
    assert config._MODE_VALUES["MARKETDATA_ASYNC"] == ("off", "shadow", "on")
    field = _field("MARKETDATA_ASYNC")
    assert config._cast_mode(field, "SHADOW") == "shadow"
    assert config._cast_mode(field, "bogus") == "off"


def test_staleness_knobs_cast_to_float():
    assert config._CASTERS["float"](_field("QUOTE_STALE_SESSION_S").default) == 60.0
    assert config._CASTERS["float"](_field("QUOTE_STALE_EXTENDED_S").default) == 300.0


@pytest.mark.parametrize("attr", sorted(V262_FIELDS))
def test_env_example_documents_the_default(attr):
    text = (REPO / ".env.example").read_text(encoding="utf-8")
    assert re.search(rf"^{attr}={re.escape(V262_FIELDS[attr][1])}$", text, re.MULTILINE)


def test_requirements_pin_httpx_with_http2_and_h2():
    lines = (REPO / "requirements.txt").read_text(encoding="utf-8").splitlines()
    assert "httpx[http2]==0.28.1" in lines
    assert any(re.fullmatch(r"h2==\d+\.\d+\.\d+", line) for line in lines)
```

- [ ] **Step 2: Write the failing mode test** — `tests/marketdata/test_async_mode.py`

```python
"""v262: MARKETDATA_ASYNC refuses shadow/on unless the shared layer is on,
so the shared Postgres budget really limits the async path (spec, Market-data loop)."""
import logging

import pytest

from swingbot import config
from swingbot.core.marketdata import async_mode


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    async_mode.reset_warned()
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    monkeypatch.setattr(config, "MARKETDATA_ASYNC", "off")
    yield
    async_mode.reset_warned()


@pytest.mark.parametrize("mode", ["off", "shadow", "on"])
def test_layer_on_passes_the_mode_through(monkeypatch, mode):
    monkeypatch.setattr(config, "MARKETDATA_ASYNC", mode)
    assert async_mode.effective_mode() == mode


@pytest.mark.parametrize("layer", ["off", "count"])
@pytest.mark.parametrize("mode", ["shadow", "on"])
def test_layer_not_on_refuses_with_one_error(monkeypatch, caplog, layer, mode):
    monkeypatch.setattr(config, "MARKETDATA_LAYER", layer)
    monkeypatch.setattr(config, "MARKETDATA_ASYNC", mode)
    with caplog.at_level(logging.ERROR, logger=async_mode.log.name):
        assert async_mode.effective_mode() == "off"
        assert async_mode.effective_mode() == "off"
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert mode in errors[0].getMessage() and layer in errors[0].getMessage()


def test_off_with_layer_off_logs_nothing(monkeypatch, caplog):
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")
    with caplog.at_level(logging.ERROR, logger=async_mode.log.name):
        assert async_mode.effective_mode() == "off"
    assert caplog.records == []


def test_unknown_value_is_off(monkeypatch):
    monkeypatch.setattr(config, "MARKETDATA_ASYNC", "turbo")
    assert async_mode.effective_mode() == "off"


def test_a_fixed_then_broken_layer_logs_again(monkeypatch, caplog):
    monkeypatch.setattr(config, "MARKETDATA_ASYNC", "on")
    with caplog.at_level(logging.ERROR, logger=async_mode.log.name):
        monkeypatch.setattr(config, "MARKETDATA_LAYER", "count")
        async_mode.effective_mode()
        monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
        assert async_mode.effective_mode() == "on"
        monkeypatch.setattr(config, "MARKETDATA_LAYER", "count")
        assert async_mode.effective_mode() == "off"
    assert len([r for r in caplog.records if r.levelno == logging.ERROR]) == 2


def test_mode_is_read_at_call_time(monkeypatch):
    assert async_mode.effective_mode() == "off"
    monkeypatch.setattr(config, "MARKETDATA_ASYNC", "shadow")     # what a SIGHUP reload does
    assert async_mode.effective_mode() == "shadow"
```

- [ ] **Step 3: Run both to verify they fail**

Run: `python scripts/dev/testrun.py file tests/test_config_v262_keys.py` then `python scripts/dev/testrun.py file tests/marketdata/test_async_mode.py`
Expected: FAIL — `StopIteration` from `_field("MARKETDATA_ASYNC")`, and `ImportError: cannot import name 'async_mode'`.

- [ ] **Step 4: Add the four fields** — `swingbot/config.py`, directly after the `YF_BUDGET_PER_MINUTE` `Field(...)` (the one whose help reads `"v171 D6. One bucket for the VM's egress IP (bot and admin)."`):

```python
    Field("MARKETDATA_ASYNC", "MARKETDATA_ASYNC", "Data Sources",
          "Async fetch path (scan)", type="select", default="off",
          options=["off", "shadow", "on"],
          help="v262. 'off' = the scan fetches frames and live prices in spawned worker "
               "processes, as before. 'shadow' = that path still serves the scan; the async "
               "path refetches the same symbols on the market-data loop afterwards and logs "
               "differences to logs/async_shadow.jsonl. 'on' = the async path serves the scan "
               "(yfinance stays in a spawned process). 'shadow' and 'on' need "
               "MARKETDATA_LAYER=on (the shared budget); otherwise they log an ERROR and run "
               "'off'. Rollback: set 'off' and SIGHUP."),
    Field("MARKETDATA_ASYNC_CONCURRENCY", "MARKETDATA_ASYNC_CONCURRENCY", "Data Sources",
          "Async fetch: requests in flight", type="number", default="4", min=1, max=8, step=1,
          help="v262. Most Alpaca requests the market-data loop has open at once, per process. "
               "Every request also takes a shared budget token first. A change applies on the "
               "next fetch after a SIGHUP; requests already in flight finish under the old limit."),
    Field("QUOTE_STALE_SESSION_S", "QUOTE_STALE_SESSION_S", "Data Sources",
          "Stale quote at alert time: regular session (s)", type="float", default="60",
          min=10, max=600, step=5,
          help="v262. In the regular session, an alert whose quote (print or bid/ask time) is "
               "older than this gets one targeted refetch before it posts; still stale after "
               "it, the alert says how old its price is."),
    Field("QUOTE_STALE_EXTENDED_S", "QUOTE_STALE_EXTENDED_S", "Data Sources",
          "Stale quote at alert time: pre-market/after-hours (s)", type="float", default="300",
          min=30, max=3600, step=30,
          help="v262. Same rule as QUOTE_STALE_SESSION_S for pre-market and after-hours. "
               "A closed session never refetches and shows 'last close, <day>'."),
```

And in `_MODE_VALUES` add one line after `"MARKETDATA_LAYER": ("off", "count", "on"),`:

```python
    "MARKETDATA_ASYNC": ("off", "shadow", "on"),
```

- [ ] **Step 5: Document them** — `.env.example`, directly after the line `YF_BUDGET_PER_MINUTE=60`:

```
# --- v262 async fetch path and quote freshness (all hot-reloadable) ---
# off = spawned-process fetches (as before); shadow = that path serves, the async path
# refetches and compares (logs/async_shadow.jsonl); on = async serves. shadow/on need MARKETDATA_LAYER=on.
MARKETDATA_ASYNC=off
MARKETDATA_ASYNC_CONCURRENCY=4
# Quote age (s) past which an alert gets one refetch: regular session / pre-market and after-hours
QUOTE_STALE_SESSION_S=60
QUOTE_STALE_EXTENDED_S=300
```

- [ ] **Step 6: Pin the dependency** — install it, read the `h2` version pip resolved, then pin both:

```bash
python -m pip install "httpx[http2]==0.28.1"
python -c "import h2, httpx; print(httpx.__version__, h2.__version__)"
```

In `requirements.txt`, directly after `alpaca-py==0.44.0`, add (replace `4.2.0` with the `h2` version printed above if it differs):

```
# v262: the async Alpaca client on the market-data loop (HTTP/2 keep-alive).
httpx[http2]==0.28.1
h2==4.2.0
```

- [ ] **Step 7: Write the mode module** — `swingbot/core/marketdata/async_mode.py`

```python
"""v262: the effective MARKETDATA_ASYNC mode.

`shadow` and `on` put async Alpaca requests on the network; each must take a
token from the shared Postgres budget first, and that budget is enforced only
with MARKETDATA_LAYER=on (budget.py: `take` answers True otherwise). So a
non-`on` layer refuses both: one ERROR per (mode, layer) pair, then `off`.
Read at call time, so a SIGHUP reload applies on the next call.
"""
from __future__ import annotations

import logging

from swingbot import config

log = logging.getLogger(__name__)

MODES = ("off", "shadow", "on")
_warned: set = set()


def effective_mode() -> str:
    mode = str(getattr(config, "MARKETDATA_ASYNC", "off")).lower()
    if mode not in MODES or mode == "off":
        return "off"
    layer = getattr(config, "MARKETDATA_LAYER", "off")
    if layer == "on":
        _warned.clear()
        return mode
    if (mode, layer) not in _warned:
        _warned.add((mode, layer))
        log.error("MARKETDATA_ASYNC=%s refused: MARKETDATA_LAYER=%s, and the shared budget is "
                  "enforced only with MARKETDATA_LAYER=on -- running 'off'", mode, layer)
    return "off"


def reset_warned() -> None:
    """Tests: forget which refusals were already logged."""
    _warned.clear()
```

- [ ] **Step 8: Run the tests to verify they pass**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/test_config_v262_keys.py` — Expected: PASS
- `python scripts/dev/testrun.py file tests/marketdata/test_async_mode.py` — Expected: PASS
- `python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py` — Expected: PASS (every schema key is in `.env.example`)
- `python scripts/dev/testrun.py file tests/test_config_v171_keys.py` — Expected: PASS (unchanged neighbours)

- [ ] **Step 9: Commit**

```bash
git add swingbot/config.py .env.example requirements.txt swingbot/core/marketdata/async_mode.py tests/test_config_v262_keys.py tests/marketdata/test_async_mode.py
git commit -m "feat(config): v262 MARKETDATA_ASYNC switch, concurrency, quote-staleness knobs and httpx[http2] (V262-2)"
```

### Task V262-3: `Asker.SCAN_SHADOW` at tier 5

**Model:** haiku — one enum member and two table rows in a pure module, with exact tests given.

**Why:** shadow requests must never spend the reserve the stop monitor and the re-quote rely on (spec, Switch and shadow soak: tier 5, `RESERVE_FRACTION[5] = 0.50`). Tier 5 held only admin askers, so the scan side gets its own (index `## Handoff` item 2).

**Files:**
- Modify: `swingbot/core/marketdata/shared/kinds.py` (`Asker` enum, `_PRIORITY`, `_QUOTE_ATTR`; lines 36-76)
- Modify: `tests/marketdata/test_shared_budget.py` (one parametrize row in `test_take_passes_the_tier_reserve`)
- Modify: `tests/marketdata/test_shared_kinds.py` (`test_priorities_put_money_first`, line 20: the priority list gains a ninth `5`; not in the ledger row, but this existing test pins the full enum and would fail otherwise)
- Create: `tests/marketdata/test_scan_shadow_asker.py`

**Interfaces:**
- Consumes: `budget.take(provider, asker) -> bool`, `budget.RESERVE_FRACTION` (exist).
- Produces (index `## Contracts`, V262-3): `Asker.SCAN_SHADOW = "scan_shadow"`; `_PRIORITY[Asker.SCAN_SHADOW] = 5`; `_QUOTE_ATTR[Asker.SCAN_SHADOW] = "QUOTE_MAX_AGE_SCAN_S"`. Added as the **last** enum member so every existing member's position is unchanged.

- [ ] **Step 1: Write the failing tests** — `tests/marketdata/test_scan_shadow_asker.py`

```python
"""v262: shadow fetches run at their own tier-5 asker, so a denied shadow
request never eats the reserve money-first callers need."""
import contextlib

import pytest

from swingbot import config
from swingbot.core.marketdata.shared import budget
from swingbot.core.marketdata.shared.kinds import PROVIDER_ALPACA, Asker, DataKind, resolve_asker, fresh_request


class _Repo:
    def __init__(self):
        self.takes = []

    def take_token(self, provider, capacity, per_minute, reserve, *, conn):
        self.takes.append((provider, capacity, per_minute, reserve))
        return True


@pytest.fixture
def repo(monkeypatch):
    r = _Repo()
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    monkeypatch.setattr(config, "ALPACA_BUDGET_PER_MINUTE", 150)
    monkeypatch.setattr(budget, "market_shared_repo", lambda: r)
    monkeypatch.setattr(budget, "side_connection", lambda: contextlib.nullcontext(None))
    return r


def test_scan_shadow_value_and_tier():
    assert Asker.SCAN_SHADOW.value == "scan_shadow"
    assert Asker("scan_shadow") is Asker.SCAN_SHADOW
    assert Asker.SCAN_SHADOW.priority == 5
    assert Asker.SCAN.priority < Asker.SCAN_SHADOW.priority


def test_scan_shadow_is_the_last_member_so_existing_order_is_unchanged():
    assert list(Asker)[-1] is Asker.SCAN_SHADOW
    assert [a.value for a in Asker][:8] == [
        "stop_monitor", "requote", "scan", "background", "admin_dashboard",
        "admin_page", "admin_fresh", "admin_refresh"]


def test_scan_shadow_takes_with_the_half_capacity_reserve(repo):
    assert budget.take(PROVIDER_ALPACA, Asker.SCAN_SHADOW) is True
    assert repo.takes == [(PROVIDER_ALPACA, 150.0, 150.0, 75.0)]


def test_scan_shadow_quote_window_is_the_scan_window(monkeypatch):
    monkeypatch.setattr(config, "QUOTE_MAX_AGE_SCAN_S", 9)
    assert Asker.SCAN_SHADOW.window_s(DataKind.QUOTE) == 9.0
    assert Asker.SCAN_SHADOW.window_s(DataKind.DAILY_BARS) == 0.0


def test_scan_shadow_is_not_rewritten_by_a_fresh_request():
    with fresh_request():
        assert resolve_asker(Asker.SCAN_SHADOW) is Asker.SCAN_SHADOW
```

- [ ] **Step 2: Update the two existing tests**

In `tests/marketdata/test_shared_kinds.py`, `test_priorities_put_money_first`:

```python
def test_priorities_put_money_first():
    assert [a.priority for a in Asker] == [1, 2, 3, 4, 5, 5, 5, 5, 5]
    assert Asker.STOP_MONITOR.priority < Asker.REQUOTE.priority < Asker.SCAN.priority
```

In `tests/marketdata/test_shared_budget.py`, the parametrize list of `test_take_passes_the_tier_reserve` gains `(Asker.SCAN_SHADOW, 75.0)`:

```python
@pytest.mark.parametrize("asker,reserve", [
    (Asker.STOP_MONITOR, 0.0), (Asker.REQUOTE, 0.0), (Asker.SCAN, 0.0),
    (Asker.BACKGROUND, 37.5), (Asker.ADMIN_DASHBOARD, 75.0), (Asker.ADMIN_PAGE, 75.0),
    (Asker.ADMIN_REFRESH, 75.0), (Asker.SCAN_SHADOW, 75.0)])
def test_take_passes_the_tier_reserve(fake, asker, reserve):
    assert budget.take(PROVIDER_ALPACA, asker) is True
    assert fake.takes == [(PROVIDER_ALPACA, 150.0, 150.0, reserve)]
```

- [ ] **Step 3: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_scan_shadow_asker.py`
Expected: FAIL — `AttributeError: SCAN_SHADOW`.

- [ ] **Step 4: Add the asker** — `swingbot/core/marketdata/shared/kinds.py`

In `class Asker`, after `ADMIN_REFRESH = "admin_refresh"`:

```python
    ADMIN_REFRESH = "admin_refresh"
    #: v262: the async path's shadow refetches. Tier 5 (reserve 0.50), so a
    #: shadow request never spends the reserve money-first callers need.
    SCAN_SHADOW = "scan_shadow"
```

`_PRIORITY` becomes:

```python
_PRIORITY = {
    Asker.STOP_MONITOR: 1, Asker.REQUOTE: 2, Asker.SCAN: 3, Asker.BACKGROUND: 4,
    Asker.ADMIN_DASHBOARD: 5, Asker.ADMIN_PAGE: 5, Asker.ADMIN_FRESH: 5,
    Asker.ADMIN_REFRESH: 5, Asker.SCAN_SHADOW: 5,
}
```

and `_QUOTE_ATTR` gains, after the `Asker.ADMIN_REFRESH` row:

```python
    Asker.SCAN_SHADOW: "QUOTE_MAX_AGE_SCAN_S",
```

- [ ] **Step 5: Run the tests to verify they pass**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/marketdata/test_scan_shadow_asker.py` — Expected: PASS (5 passed)
- `python scripts/dev/testrun.py file tests/marketdata/test_shared_kinds.py` — Expected: PASS
- `python scripts/dev/testrun.py file tests/marketdata/test_shared_budget.py` — Expected: PASS
- `python scripts/dev/testrun.py file tests/marketdata/test_shared_counters.py` — Expected: PASS (counters key on `asker.value`; a new value is just a new key)

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/marketdata/shared/kinds.py tests/marketdata/test_scan_shadow_asker.py tests/marketdata/test_shared_kinds.py tests/marketdata/test_shared_budget.py
git commit -m "feat(marketdata): v262 Asker.SCAN_SHADOW at tier 5 for shadow refetches (V262-3)"
```

# Phase 2 — Async Alpaca client

### Task V262-4: Async Alpaca client core: one gated request (auth headers, errors, `provider.call`, `from_config`)

**Model:** sonnet — a new self-contained client module against a fixed contract, tested through an httpx mock transport.

**Cross-plan gate:** needs **V261-8** merged (`swingbot/core/marketdata/call_events.py`: `emit_call`, `outcome_of`, `http_status`). Check with `git grep -n "def emit_call" -- swingbot/core/marketdata/call_events.py`; no hit means stop and report. Needs V262-2 (`httpx[http2]` installed and pinned).

**Split:** this task builds the client and its single-request path; V262-4b adds the paginated `daily_bars` on top of it.

**Files:**
- Create: `swingbot/core/marketdata/providers/alpaca_async.py`
- Create: `tests/marketdata/test_alpaca_async_bars.py` (suite `market-data`)

**Interfaces:**
- Consumes: `AlpacaMiss`, `AlpacaAuthError` (`swingbot/core/marketdata/providers/alpaca_provider.py:58,62`); `PROVIDER_ALPACA` (`shared/kinds.py`); `router._active_provider()` (`router.py:183`); V261-8 `call_events.emit_call(provider, kind, symbols, started, outcome, status)`, `call_events.outcome_of(exc, result, *, late)`, `call_events.http_status(exc)`.
- Produces (index `## Contracts`, V262-4):
  - `DATA_URL = "https://data.alpaca.markets"`, `BARS_URL = f"{DATA_URL}/v2/stocks/bars"`, `CONNECT_TIMEOUT_S = 3.0`, `READ_TIMEOUT_S = 10.0`.
  - `class BudgetDenied(AlpacaMiss)`.
  - `class AsyncAlpaca(key_id, secret, live_feed="iex", *, client=None, now=None, gate=None, slot=None)` — `gate(kind)` awaited before each HTTP request (`kind` is `"bars"` or `"snapshots"`); False raises `BudgetDenied` and sends nothing. `slot()` is an async context manager around each HTTP request (default `contextlib.nullcontext`). 401/403 raise `AlpacaAuthError` (with `.status_code`); timeouts, transport errors, other 4xx/5xx (with `.status_code`) and non-JSON or non-object bodies raise `AlpacaMiss`. Every sent request emits one `provider.call` (`kind` `"bars"` for bars, `"quotes"` for snapshots, as the router emits them).
  - `async AsyncAlpaca._get(url: str, params: dict, kind: str, symbols: int) -> dict` (private; V262-4b and V262-5 build on it).
  - `async aclose() -> None` (closes only a client it built).
  - `from_config(*, gate=None, slot=None, client=None) -> AsyncAlpaca | None` — None whenever the sync router has no active Alpaca provider.

**Design notes:** the client sends the API keys as `APCA-API-KEY-ID` / `APCA-API-SECRET-KEY` headers on every request (so an injected test client sees them too), and it never reads or writes any cache (and never `data/backtest_cache/`); cache writes stay with the existing store functions (parts 2-3). `from_config` asks the sync router first, so the async path never routes around a disabled provider, missing keys or an open breaker.

- [ ] **Step 1: Write the failing tests** — `tests/marketdata/test_alpaca_async_bars.py`

```python
"""v262: the async Alpaca client's request path -- auth headers, error
mapping, budget gate, concurrency slot, provider.call -- and, from V262-4b,
paginated daily bars that frame exactly like the sync provider."""
import asyncio
import contextlib
import json
import pathlib
from datetime import datetime, timezone

import httpx
import pandas as pd
import pytest

from swingbot import config
from swingbot.core.marketdata.providers import alpaca_async as aa
from swingbot.core.marketdata.providers import alpaca_provider as ap

FIX = pathlib.Path(__file__).parent / "fixtures"
NOW = datetime(2026, 9, 25, 15, 0, tzinfo=timezone.utc)
TICKERS = ["AAPL", "MSFT", "BRK-B"]
OK_BODY = {"bars": {"AAPL": []}, "next_page_token": None}


@pytest.fixture(autouse=True)
def calls(monkeypatch):
    seen = []
    monkeypatch.setattr(aa.call_events, "emit_call",
                        lambda provider, kind, symbols, started, outcome, status:
                        seen.append((provider, kind, symbols, outcome, status)))
    return seen


class Recorder:
    """MockTransport handler; `respond` overrides the default answer."""

    def __init__(self, respond=None):
        self.requests = []
        self.respond = respond

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.respond is not None:
            return self.respond(request)
        return httpx.Response(200, json=OK_BODY)


def _client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _async(handler, **kw):
    return aa.AsyncAlpaca("k", "s", "iex", client=_client(handler), now=lambda: NOW, **kw)


def _run(coro):
    return asyncio.run(coro)


def _get(alp):
    return alp._get(aa.BARS_URL, {"symbols": "AAPL"}, "bars", 1)


def test_get_sends_the_keys_and_returns_the_body(calls):
    rec = Recorder()
    assert _run(_get(_async(rec))) == OK_BODY
    (req,) = rec.requests
    assert (req.url.host, req.url.path) == ("data.alpaca.markets", "/v2/stocks/bars")
    assert req.url.params["symbols"] == "AAPL"
    assert (req.headers["APCA-API-KEY-ID"], req.headers["APCA-API-SECRET-KEY"]) == ("k", "s")
    assert calls == [("alpaca", "bars", 1, "ok", None)]


@pytest.mark.parametrize("status", [401, 403])
def test_auth_status_raises_auth_error(calls, status):
    rec = Recorder(respond=lambda r: httpx.Response(status, json={"message": "forbidden"}))
    with pytest.raises(ap.AlpacaAuthError) as info:
        _run(_get(_async(rec)))
    assert info.value.status_code == status
    assert calls == [("alpaca", "bars", 1, "error", status)]


def test_429_is_a_ratelimited_miss(calls):
    rec = Recorder(respond=lambda r: httpx.Response(429, json={"message": "too many"}))
    with pytest.raises(ap.AlpacaMiss) as info:
        _run(_get(_async(rec)))
    assert not isinstance(info.value, ap.AlpacaAuthError)
    assert calls == [("alpaca", "bars", 1, "ratelimited", 429)]


def test_server_error_is_a_miss(calls):
    rec = Recorder(respond=lambda r: httpx.Response(503, text="unavailable"))
    with pytest.raises(ap.AlpacaMiss) as info:
        _run(_get(_async(rec)))
    assert info.value.status_code == 503
    assert calls == [("alpaca", "bars", 1, "error", 503)]


def test_timeout_raises_a_miss_with_the_timeout_as_cause(calls):
    def respond(request):
        raise httpx.ReadTimeout("read timed out", request=request)

    with pytest.raises(ap.AlpacaMiss) as info:
        _run(_get(_async(Recorder(respond=respond))))
    assert isinstance(info.value.__cause__, httpx.ReadTimeout)
    assert calls == [("alpaca", "bars", 1, "timeout", None)]


def test_transport_error_is_a_miss():
    def respond(request):
        raise httpx.ConnectError("dns failure", request=request)

    with pytest.raises(ap.AlpacaMiss):
        _run(_get(_async(Recorder(respond=respond))))


@pytest.mark.parametrize("respond", [
    lambda r: httpx.Response(200, text="<html>gateway</html>"),
    lambda r: httpx.Response(200, json=["not", "an", "object"]),
], ids=["not-json", "not-an-object"])
def test_unusable_body_is_a_miss(respond):
    with pytest.raises(ap.AlpacaMiss):
        _run(_get(_async(Recorder(respond=respond))))


def test_gate_runs_first_and_a_denial_sends_nothing(calls):
    kinds = []

    async def allow(kind):
        kinds.append(kind)
        return True

    async def deny(kind):
        return False

    _run(_get(_async(Recorder(), gate=allow)))
    assert kinds == ["bars"]
    rec = Recorder()
    calls.clear()
    with pytest.raises(aa.BudgetDenied):
        _run(_get(_async(rec, gate=deny)))
    assert rec.requests == [] and calls == []
    assert issubclass(aa.BudgetDenied, ap.AlpacaMiss)


def test_slot_wraps_the_request():
    entered = []

    @contextlib.asynccontextmanager
    async def slot():
        entered.append("in")
        yield
        entered.append("out")

    _run(_get(_async(Recorder(), slot=slot)))
    assert entered == ["in", "out"]


def test_injected_client_is_not_closed_by_aclose():
    client = _client(Recorder())
    alp = aa.AsyncAlpaca("k", "s", client=client, now=lambda: NOW)
    _run(alp.aclose())
    assert client.is_closed is False


def test_built_client_uses_http2_and_the_spec_timeouts():
    alp = aa.AsyncAlpaca("k", "s")
    timeout = alp._client.timeout
    assert (timeout.connect, timeout.read) == (aa.CONNECT_TIMEOUT_S, aa.READ_TIMEOUT_S)
    assert (aa.CONNECT_TIMEOUT_S, aa.READ_TIMEOUT_S) == (3.0, 10.0)
    _run(alp.aclose())
    assert alp._client.is_closed is True


def test_from_config_follows_the_routers_active_provider(monkeypatch):
    from swingbot.core.marketdata.providers import router
    monkeypatch.setattr(config, "ALPACA_API_KEY_ID", "kid")
    monkeypatch.setattr(config, "ALPACA_API_SECRET_KEY", "sec")
    monkeypatch.setattr(config, "ALPACA_DATA_FEED_LIVE", "IEX")
    monkeypatch.setattr(router, "_active_provider", lambda: None)
    assert aa.from_config(client=_client(Recorder())) is None
    monkeypatch.setattr(router, "_active_provider", lambda: object())
    alp = aa.from_config(client=_client(Recorder()))
    assert isinstance(alp, aa.AsyncAlpaca)
    assert alp._live_feed == "iex"
    assert alp._headers == {"APCA-API-KEY-ID": "kid", "APCA-API-SECRET-KEY": "sec"}
```

(`json`, `pathlib`, `pd`, `FIX` and `TICKERS` are used by the V262-4b tests appended to this file.)

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_alpaca_async_bars.py`
Expected: FAIL — `ImportError: cannot import name 'alpaca_async'`.

- [ ] **Step 3: Write the client core** — `swingbot/core/marketdata/providers/alpaca_async.py`

```python
"""v262: the async Alpaca market-data client (httpx, HTTP/2, keep-alive).

Runs on the market-data loop (md_loop), never the Discord loop. Same answers
as the sync AlpacaProvider: bars go through the same `_frames_from_raw` and
`to_yf_daily`; snapshots are parsed into alpaca-py's own models and judged by
the sync provider's verdict code. Every failure is an AlpacaMiss (auth:
AlpacaAuthError; a denied budget token: BudgetDenied), so the router's
fallback logic is unchanged. Two injected callables keep this module free of
loop and budget policy: `gate(kind)` (a budget token, awaited before each
request) and `slot()` (the concurrency limit around each request).
"""
from __future__ import annotations

import contextlib
import time
from datetime import datetime, timezone
from typing import AsyncContextManager, Awaitable, Callable

import httpx
from alpaca.data.enums import DataFeed

from swingbot import config
from swingbot.core.marketdata import call_events
from swingbot.core.marketdata.providers.alpaca_provider import AlpacaAuthError, AlpacaMiss
from swingbot.core.marketdata.shared.kinds import PROVIDER_ALPACA

DATA_URL = "https://data.alpaca.markets"
BARS_URL = f"{DATA_URL}/v2/stocks/bars"
CONNECT_TIMEOUT_S = 3.0
READ_TIMEOUT_S = 10.0
_CALL_KIND = {"bars": "bars", "snapshots": "quotes"}   # provider.call kinds, as the router emits them


class BudgetDenied(AlpacaMiss):
    """The shared budget refused this request's token; nothing was sent."""


def _default_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        http2=True,
        timeout=httpx.Timeout(READ_TIMEOUT_S, connect=CONNECT_TIMEOUT_S),
        limits=httpx.Limits(max_connections=8, max_keepalive_connections=8, keepalive_expiry=30.0))


def _with_status(exc: AlpacaMiss, status: int) -> AlpacaMiss:
    exc.status_code = status
    return exc


def _checked(resp: httpx.Response, url: str) -> dict:
    status = resp.status_code
    if status in (401, 403):
        raise _with_status(AlpacaAuthError(f"{url}: HTTP {status}"), status)
    if status >= 400:
        raise _with_status(AlpacaMiss(f"{url}: HTTP {status}"), status)
    body = resp.json()
    if not isinstance(body, dict):
        raise AlpacaMiss(f"{url}: unexpected body {type(body).__name__}")
    return body


def _as_miss(exc: Exception, url: str) -> AlpacaMiss:
    if isinstance(exc, AlpacaMiss):
        return exc
    miss = AlpacaMiss(f"{url}: {type(exc).__name__}: {exc}")
    miss.__cause__ = exc          # set now: outcome_of reads the cause before the raise
    return miss


class AsyncAlpaca:
    def __init__(self, key_id: str, secret: str, live_feed: str = "iex", *,
                 client: httpx.AsyncClient | None = None,
                 now: Callable[[], datetime] | None = None,
                 gate: Callable[[str], Awaitable[bool]] | None = None,
                 slot: Callable[[], AsyncContextManager] | None = None):
        self._owns_client = client is None
        self._client = client if client is not None else _default_client()
        self._headers = {"APCA-API-KEY-ID": key_id, "APCA-API-SECRET-KEY": secret}
        self._live_feed = DataFeed(live_feed.lower()).value
        self._now = now or (lambda: datetime.now(timezone.utc))
        self._gate = gate
        self._slot = slot or contextlib.nullcontext

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def _get(self, url: str, params: dict, kind: str, symbols: int) -> dict:
        """One HTTP request: budget token, then the slot, then the call.
        Emits one provider.call per request actually sent."""
        if self._gate is not None and not await self._gate(kind):
            raise BudgetDenied(f"alpaca {kind}: shared budget denied")
        started = time.monotonic()
        try:
            async with self._slot():
                resp = await self._client.get(url, params=params, headers=self._headers)
            body = _checked(resp, url)
        except (httpx.HTTPError, ValueError, AlpacaMiss) as exc:
            miss = _as_miss(exc, url)
            self._emit(kind, symbols, started, miss, None)
            if miss is exc:
                raise
            raise miss from exc
        self._emit(kind, symbols, started, None, body)
        return body

    @staticmethod
    def _emit(kind, symbols, started, exc, result) -> None:
        call_events.emit_call(PROVIDER_ALPACA, _CALL_KIND[kind], symbols, started,
                              call_events.outcome_of(exc, result, late=False),
                              call_events.http_status(exc))


def from_config(*, gate=None, slot=None, client=None) -> AsyncAlpaca | None:
    """An AsyncAlpaca on the configured keys and live feed, or None whenever
    the sync router has no active Alpaca provider (disabled, no keys, or a
    breaker open) -- the async path never routes around the breaker."""
    from swingbot.core.marketdata.providers import router
    if router._active_provider() is None:
        return None
    return AsyncAlpaca(config.ALPACA_API_KEY_ID, config.ALPACA_API_SECRET_KEY,
                       config.ALPACA_DATA_FEED_LIVE, client=client, gate=gate, slot=slot)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/marketdata/test_alpaca_async_bars.py` — Expected: PASS
- `python scripts/dev/complexity_gate.py` — Expected: no function in `alpaca_async.py` at or above 15.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/marketdata/providers/alpaca_async.py tests/marketdata/test_alpaca_async_bars.py
git commit -m "feat(marketdata): v262 async Alpaca client core -- gated HTTP/2 request, error mapping, provider.call (V262-4)"
```

### Task V262-4b: Async Alpaca client: paginated daily bars (per-symbol concat, one end clamp)

**Model:** sonnet — one method family on the V262-4 client, pinned to the sync provider by recorded JSON.

**Cross-plan gate:** as V262-4 (V261-8 merged); needs V262-4.

**Files:**
- Modify: `swingbot/core/marketdata/providers/alpaca_async.py` (imports, `MAX_PAGES`, `_iso`, three `AsyncAlpaca` methods)
- Modify: `tests/marketdata/test_alpaca_async_bars.py` (append the bars tests)
- Create: `tests/marketdata/fixtures/alpaca_bars_page1.json`, `tests/marketdata/fixtures/alpaca_bars_page2.json` (a data folder inside `tests/marketdata/`, already in suite `market-data`; no suite change)

**Interfaces:**
- Consumes: `AsyncAlpaca._get`, `BARS_URL`, `BudgetDenied` (V262-4); `_frames_from_raw(raw) -> dict`, `_start_for(period, now)`, `SIP_DELAY`, `ROWS_PER_PAGE` (`alpaca_provider.py:20-81`); `base.to_alpaca_symbol`, `base.to_yf_daily`.
- Produces (index `## Contracts`, V262-4): `MAX_PAGES = 100`; `async AsyncAlpaca.daily_bars(tickers: list[str], period: str) -> dict[str, pd.DataFrame]` — same keys, columns and values as `AlpacaProvider.daily_bars`. One batch per call: callers split with `symbols_per_request`, as the router does today.

**Design notes:**
- `/v2/stocks/bars` paginates by **total bars across symbols**, so one symbol can continue on the next page. Pages accumulate into one `{symbol: [bar, ...]}` dict before `_frames_from_raw`, so a split symbol frames exactly like the sync path's single (alpaca-py-paginated) response.
- The `end` clamp `now - SIP_DELAY` is computed **once per call** and sent on every page, as the sync `_bars` computes it once per call.
- Query parameters match what alpaca-py sends for `StockBarsRequest(..., feed=SIP, adjustment=ALL)` with `page_size=10_000`: `symbols` (comma list of Alpaca symbols), `timeframe=1Day`, `start`, `end` (UTC ISO), `adjustment=all`, `feed=sip`, `limit=10000`, plus `page_token` from page 2 on.
- A token that never ends is a miss after `MAX_PAGES` requests, never a hang.

- [ ] **Step 1: Add the recorded pages** — `tests/marketdata/fixtures/alpaca_bars_page1.json`

```json
{
  "bars": {
    "AAPL": [
      {"t": "2026-09-21T04:00:00Z", "o": 180.1, "h": 182.4, "l": 179.6, "c": 181.9, "v": 51234567, "n": 612345, "vw": 181.2},
      {"t": "2026-09-22T04:00:00Z", "o": 182.0, "h": 184.0, "l": 181.5, "c": 183.6, "v": 48765432, "n": 598765, "vw": 183.0},
      {"t": "2026-09-23T04:00:00Z", "o": 183.5, "h": 185.2, "l": 182.9, "c": 184.8, "v": 45678901, "n": 587654, "vw": 184.1}
    ],
    "MSFT": [
      {"t": "2026-09-21T04:00:00Z", "o": 405.0, "h": 409.9, "l": 404.2, "c": 408.8, "v": 21234567, "n": 312345, "vw": 407.5},
      {"t": "2026-09-22T04:00:00Z", "o": 408.9, "h": 411.0, "l": 407.1, "c": 410.4, "v": 19876543, "n": 301234, "vw": 409.6}
    ]
  },
  "next_page_token": "TVNGVHwyMDI2LTA5LTIzVDA0OjAwOjAwWg=="
}
```

`tests/marketdata/fixtures/alpaca_bars_page2.json`:

```json
{
  "bars": {
    "MSFT": [
      {"t": "2026-09-23T04:00:00Z", "o": 410.5, "h": 412.3, "l": 409.0, "c": 411.7, "v": 18765432, "n": 298765, "vw": 410.9}
    ],
    "BRK.B": [
      {"t": "2026-09-21T04:00:00Z", "o": 468.0, "h": 470.2, "l": 467.1, "c": 469.9, "v": 3123456, "n": 45678, "vw": 469.0},
      {"t": "2026-09-22T04:00:00Z", "o": 470.0, "h": 471.5, "l": 468.8, "c": 470.7, "v": 2987654, "n": 43210, "vw": 470.2},
      {"t": "2026-09-23T04:00:00Z", "o": 470.8, "h": 472.0, "l": 469.9, "c": 471.4, "v": 2876543, "n": 41234, "vw": 471.0}
    ]
  },
  "next_page_token": null
}
```

- [ ] **Step 2: Append the failing tests** — end of `tests/marketdata/test_alpaca_async_bars.py`

```python
# --- V262-4b: paginated daily bars ---------------------------------------

def _page(n):
    return json.loads((FIX / f"alpaca_bars_page{n}.json").read_text(encoding="utf-8"))


def _paged(request):
    """Page 1 without a token, page 2 with it."""
    return httpx.Response(200, json=_page(2 if request.url.params.get("page_token") else 1))


def _merged_raw():
    raw = {}
    for n in (1, 2):
        for sym, bars in _page(n)["bars"].items():
            raw.setdefault(sym, []).extend(bars)
    return raw


class SyncFake:
    """The sync bars client (raw_data=True) answering with every page merged."""

    def __init__(self, raw):
        self.raw = raw

    def get_stock_bars(self, req):
        return self.raw


def test_split_symbol_frames_identically_to_the_sync_provider():
    got = _run(_async(Recorder(respond=_paged)).daily_bars(TICKERS, "2y"))
    sync = ap.AlpacaProvider("k", "s", "iex", client=SyncFake(_merged_raw()), now=lambda: NOW)
    want = sync.daily_bars(TICKERS, "2y")
    assert set(got) == set(want) == {"AAPL", "MSFT", "BRK-B"}
    for ticker in want:
        pd.testing.assert_frame_equal(got[ticker], want[ticker])
    assert len(got["MSFT"]) == 3          # two bars on page 1, one on page 2


def test_pages_share_one_end_clamp_and_the_sip_all_parameters():
    rec = Recorder(respond=_paged)
    _run(_async(rec).daily_bars(TICKERS, "2y"))
    assert len(rec.requests) == 2
    first, second = (r.url.params for r in rec.requests)
    assert first["symbols"] == second["symbols"] == "AAPL,MSFT,BRK.B"
    assert (first["timeframe"], first["adjustment"], first["feed"], first["limit"]) == (
        "1Day", "all", "sip", "10000")
    assert first["end"] == second["end"] == (NOW - ap.SIP_DELAY).isoformat()
    assert first["start"] == second["start"] == ap._start_for("2y", NOW).isoformat()
    assert "page_token" not in first
    assert second["page_token"] == _page(1)["next_page_token"]


def test_each_page_takes_a_token_enters_the_slot_and_emits(calls):
    kinds, entered = [], []

    async def gate(kind):
        kinds.append(kind)
        return True

    @contextlib.asynccontextmanager
    async def slot():
        entered.append(1)
        yield

    _run(_async(Recorder(respond=_paged), gate=gate, slot=slot).daily_bars(TICKERS, "2y"))
    assert kinds == ["bars", "bars"] and len(entered) == 2
    assert calls == [("alpaca", "bars", 3, "ok", None), ("alpaca", "bars", 3, "ok", None)]


def test_a_denied_second_page_fails_the_batch():
    answers = iter([True, False])

    async def gate(kind):
        return next(answers)

    with pytest.raises(aa.BudgetDenied):
        _run(_async(Recorder(respond=_paged), gate=gate).daily_bars(TICKERS, "2y"))


def test_symbol_absent_from_every_page_is_absent():
    got = _run(_async(Recorder(respond=_paged)).daily_bars(["AAPL", "ZZZZ"], "1y"))
    assert set(got) == {"AAPL"}


def test_endless_pagination_is_a_miss(monkeypatch):
    monkeypatch.setattr(aa, "MAX_PAGES", 3)
    rec = Recorder(respond=lambda r: httpx.Response(200, json={"bars": {}, "next_page_token": "again"}))
    with pytest.raises(ap.AlpacaMiss, match="pages"):
        _run(_async(rec).daily_bars(["AAPL"], "1y"))
    assert len(rec.requests) == 3
```

- [ ] **Step 3: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_alpaca_async_bars.py`
Expected: FAIL — `AttributeError: 'AsyncAlpaca' object has no attribute 'daily_bars'` (the V262-4 tests still pass).

- [ ] **Step 4: Add the bars path** — `swingbot/core/marketdata/providers/alpaca_async.py`

Imports: add `import pandas as pd` (after `import httpx`), widen the `alpaca_provider` import and add the `base` import:

```python
import httpx
import pandas as pd
from alpaca.data.enums import DataFeed
...
from swingbot.core.marketdata.providers.alpaca_provider import (
    ROWS_PER_PAGE, SIP_DELAY, AlpacaAuthError, AlpacaMiss, _frames_from_raw, _start_for)
from swingbot.core.marketdata.providers.base import to_alpaca_symbol, to_yf_daily
```

Constant, below `READ_TIMEOUT_S`, and a helper above `_default_client`:

```python
MAX_PAGES = 100            # a token that never ends is a miss, not a hang
```

```python
def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat()
```

Methods on `AsyncAlpaca`, after `_emit`:

```python
    async def _paged_bars(self, params: dict, symbols: int) -> dict:
        """Every page of one bars request, concatenated per symbol: the
        endpoint pages by total bars, so a symbol can span pages."""
        raw: dict = {}
        token = None
        for _ in range(MAX_PAGES):
            page = dict(params, page_token=token) if token else params
            body = await self._get(BARS_URL, page, "bars", symbols)
            for symbol, bars in (body.get("bars") or {}).items():
                raw.setdefault(symbol, []).extend(bars or [])
            token = body.get("next_page_token")
            if not token:
                return raw
        raise AlpacaMiss(f"bars: more than {MAX_PAGES} pages")

    async def _bars(self, tickers, timeframe: str, start: datetime) -> dict:
        end = self._now() - SIP_DELAY            # one clamp for the whole batch
        by_symbol = {to_alpaca_symbol(t): t for t in tickers}
        params = {"symbols": ",".join(by_symbol), "timeframe": timeframe,
                  "start": _iso(start), "end": _iso(end), "adjustment": "all",
                  "feed": "sip", "limit": ROWS_PER_PAGE}
        raw = await self._paged_bars(params, len(by_symbol))
        return {by_symbol[s]: df for s, df in _frames_from_raw(raw).items() if s in by_symbol}

    async def daily_bars(self, tickers: list[str], period: str) -> dict[str, pd.DataFrame]:
        """Same keys, columns and values as AlpacaProvider.daily_bars. One
        batch: callers split with symbols_per_request, as the router does."""
        raw = await self._bars(tickers, "1Day", _start_for(period, self._now()))
        return {t: to_yf_daily(df) for t, df in raw.items() if not df.empty}
```

- [ ] **Step 5: Run the tests to verify they pass**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/marketdata/test_alpaca_async_bars.py` — Expected: PASS
- `python scripts/dev/testrun.py file tests/marketdata/test_alpaca_provider.py` — Expected: PASS (sync provider untouched)
- `python scripts/dev/complexity_gate.py` — Expected: no function in `alpaca_async.py` at or above 15.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/marketdata/providers/alpaca_async.py tests/marketdata/test_alpaca_async_bars.py tests/marketdata/fixtures/alpaca_bars_page1.json tests/marketdata/fixtures/alpaca_bars_page2.json
git commit -m "feat(marketdata): v262 async Alpaca daily bars -- pagination, per-symbol concat, one end clamp (V262-4b)"
```
