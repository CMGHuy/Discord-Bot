# v282 — Scan and issue a trade in under 30 seconds — Part 4: new tickers

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2027-01-01-v282-scan-and-issue-under-30s-design.md](../specs/2027-01-01-v282-scan-and-issue-under-30s-design.md)
**Index:** [2027-01-01-v282-scan-and-issue-under-30s_0-index.md](2027-01-01-v282-scan-and-issue-under-30s_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope of this part: a bulk add to the watchlist no longer stalls the scan. V282-10 says what a new ticker is, V282-11
lets the refresher fetch its history, V282-12 decides what a scan leaves out, V282-13 puts that into the base scan and
the SHORT lane, and V282-14 tells the partner when a scan had nothing to scan.

Order: V282-10 → V282-11 (after it, or beside V282-12) → V282-12 → V282-13 (also after V282-8) → V282-14.

**Nothing is stored.** The daily files are the state: a ticker is new while its file is missing. Removal, a restart
and a second refresher therefore need no code.

**Database.** The new test files need no database. `test_crawl_delta_path.py` (V282-13) does, because the crawl reads
the stop flag: run `/replicate-prod-db` once per session first. A *skipped* test there proves nothing.

# Phase A — Release A: new tickers

### Task V282-10: What a new ticker is

**Model:** sonnet — one small module, but its rule decides which tickers a scan may leave out.

**Files:**
- Create: `swingbot/core/marketdata/first_load.py`
- Test: `tests/marketdata/test_first_load.py` (new; suite `marketdata` owns the directory)

**Interfaces:**
- Consumes (all existing): `daily_delta.cache_file(ticker, basis)`, `daily_delta.read_daily(ticker, basis)`,
  `daily_delta.read_meta(ticker, basis)`, `daily_delta.BASIS_ALPACA`, `daily_delta.BASIS_YF`,
  `providers.base.BASIS_ALPACA_RTH`, `data_store._frame_signature(path)`, `spot_metals.is_spot_metal`,
  `ticker_utils.candidate_symbols`.
- Produces, for V282-11 and V282-12:
  - `first_load.is_new(ticker: str) -> bool`
  - `first_load.new_tickers(tickers: Iterable[str]) -> list[str]`: order and spelling of the caller

The rule is Handoff 7's:

| Files on disk | New? | Why |
|---|---|---|
| none | yes | the first full fetch is still to come |
| a readable file of either Alpaca basis | no | `no-meta`, `basis-switch` and `window-cap` refetches stay inline, as today |
| a readable yfinance file with its delta sidecar | no | a ticker Alpaca does not serve only ever gets this |
| a yfinance file without a sidecar | yes | `market_data_refresh` in the bot wrote it; the delta crawl has not run |
| a file that cannot be read | as if it were missing | the crawl would also fetch it in full |

- [ ] **Step 1: Write the failing tests**

Create `tests/marketdata/test_first_load.py`:

```python
"""v282: a new ticker is one without a usable daily file."""
import os
from datetime import date, datetime, timezone

import pytest

from swingbot import config
from swingbot.core.marketdata import daily_delta as dd, data_store, first_load
from swingbot.core.marketdata.providers.base import BASIS_ALPACA_RTH
from swingbot.core.marketdata.shared.kinds import Asker
from tests.helpers import make_ohlcv
from tests.marketdata.daily_fakes import Market

TODAY = date(2026, 10, 16)
NOW = datetime(2026, 10, 16, 14, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def files(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for key, value in {"DAILY_DELTA_FETCH": True, "MARKETDATA_LAYER": "off", "ALPACA_ENABLED": True,
                       "ALPACA_ANCHOR_DATE": "2026-01-05", "RTH_BAR_SOURCE": "provider"}.items():
        monkeypatch.setattr(config, key, value)
    monkeypatch.setattr(first_load, "_verdicts", {})
    data_store.clear_normalized_frame_cache()


def _csv(ticker, basis, text=None):
    path = dd.cache_file(ticker, basis)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if text is None:
        make_ohlcv([100.0, 101.0, 102.0]).to_csv(path)
    else:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
    return path


def _sidecar(ticker, basis):
    dd._write_meta(ticker, basis, dd.DailyMeta(basis, "2026-10-15", "2026-10-15", "2026-01-05", 100.0))


def _load(ticker, market=None):
    market = market or Market()
    window, full = market.providers(TODAY)
    dd.delta_update([ticker], asker=Asker.BACKGROUND, now=NOW, fetch_window=window, fetch_full=full)
    return market


def test_a_ticker_without_any_file_is_new():
    assert first_load.is_new("AAPL") and first_load.is_new("SAP.DE")


@pytest.mark.parametrize("ticker", ["AAPL", "SAP.DE"])
def test_the_first_load_ends_it(ticker):
    _load(ticker)
    assert not first_load.is_new(ticker)


def test_a_ticker_alpaca_does_not_serve_ends_on_its_yfinance_file():
    _load("AAPL", Market(missing={("full", dd.BASIS_ALPACA)}))
    assert not os.path.exists(dd.cache_file("AAPL", dd.BASIS_ALPACA))
    assert not first_load.is_new("AAPL")


@pytest.mark.parametrize("ticker", ["AAPL", "SAP.DE"])
def test_a_yfinance_file_counts_only_with_its_sidecar(ticker):
    """The bot's market_data_refresh writes this path without one (Handoff 7)."""
    _csv(ticker, dd.BASIS_YF)
    assert first_load.is_new(ticker)
    _sidecar(ticker, dd.BASIS_YF)
    assert not first_load.is_new(ticker)


@pytest.mark.parametrize("basis", [dd.BASIS_ALPACA, BASIS_ALPACA_RTH])
@pytest.mark.parametrize("source", ["provider", "rebuild"])
def test_either_alpaca_file_means_known_whatever_the_switch_says(monkeypatch, basis, source):
    """A basis switch of a known ticker stays an inline refetch; no sidecar needed."""
    monkeypatch.setattr(config, "RTH_BAR_SOURCE", source)
    _csv("AAPL", basis)
    assert not first_load.is_new("AAPL")


@pytest.mark.parametrize("text", ["", "not,a,price,file\n1,2,3,4\n"])
def test_an_unusable_file_is_no_file(text):
    _csv("AAPL", dd.BASIS_ALPACA, text)
    assert first_load.is_new("AAPL")


@pytest.mark.parametrize("ticker", ["XAUUSD", "XAGUSD", "SPX", "EURUSD", "", "  "])
def test_spot_metals_and_aliased_tickers_are_never_new(ticker):
    assert not first_load.is_new(ticker)


def test_nothing_is_new_with_the_delta_crawl_off(monkeypatch):
    monkeypatch.setattr(config, "DAILY_DELTA_FETCH", False)
    assert not first_load.is_new("AAPL") and first_load.new_tickers(["AAPL"]) == []


def test_the_order_is_kept_and_the_spelling_is_the_callers():
    _csv("MSFT", dd.BASIS_ALPACA)
    assert first_load.new_tickers(["ZZZ", "MSFT", "aapl", "SPX", "BBB"]) == ["ZZZ", "aapl", "BBB"]


def test_a_file_is_parsed_once_per_version(monkeypatch):
    path = _csv("AAPL", dd.BASIS_ALPACA)
    reads = []
    real = dd.read_daily
    monkeypatch.setattr(dd, "read_daily", lambda *a: reads.append(a) or real(*a))
    assert [first_load.is_new("AAPL") for _ in range(3)] == [False] * 3
    assert len(reads) == 1
    os.remove(path)
    assert first_load.is_new("AAPL")
    _csv("AAPL", dd.BASIS_ALPACA, "")
    assert first_load.is_new("AAPL") and len(reads) == 2
```

- [ ] **Step 2: Run them; they must fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_first_load.py`
Expected: a collection error, `ImportError: cannot import name 'first_load'`.

- [ ] **Step 3: Write the module**

Create `swingbot/core/marketdata/first_load.py`. `_verdicts` keeps one small tuple per file, so the question is cheap
enough to ask for 200 tickers in every scan; a changed file has a new signature and is read again.

```python
"""v282: which tickers still wait for their first daily file.

A new ticker needs a full history fetch, which is slow. The refresher makes it
(`refresher/first_load_job.py`) and the scan leaves the ticker out until then
(`scanning/warming.py`). Both ask this module, so they cannot disagree.

New means: no readable file on either Alpaca basis, and no readable yfinance file
with its delta sidecar. The yfinance half matters for a ticker Alpaca does not
serve, which only ever gets that file. The sidecar matters because the bot's
`market_data_refresh` loop writes the same path without one, usually before the
Alpaca file exists. A file of either Alpaca basis means "known": a switch of
RTH_BAR_SOURCE refetches inline, as before.

Never new: everything while DAILY_DELTA_FETCH is off, spot metals, and aliased
tickers (SPX, EURUSD). None of these uses the delta files.
"""
from __future__ import annotations

from typing import Iterable

from swingbot import config
from swingbot.core.marketdata import daily_delta, data_store, spot_metals
from swingbot.core.marketdata.providers.base import BASIS_ALPACA_RTH
from swingbot.core.marketdata.ticker_utils import candidate_symbols

_ALPACA_BASES = (daily_delta.BASIS_ALPACA, BASIS_ALPACA_RTH)

#: path -> (file signature, readable). The scan asks for every ticker and the
#: refresher does so every 30 s: each version of a file is parsed once.
_verdicts: dict[str, tuple[tuple[int, int, int], bool]] = {}


def _readable(ticker: str, basis: str) -> bool:
    path = daily_delta.cache_file(ticker, basis)
    signature = data_store._frame_signature(path)
    if signature is None:
        return False
    known = _verdicts.get(path)
    if known is not None and known[0] == signature:
        return known[1]
    verdict = daily_delta.read_daily(ticker, basis) is not None
    _verdicts[path] = (signature, verdict)
    return verdict


def _uses_delta_files(ticker: str) -> bool:
    return not spot_metals.is_spot_metal(ticker) and len(candidate_symbols(ticker)) == 1


def is_new(ticker: str) -> bool:
    """True while `ticker` has no usable daily file (see the module docstring)."""
    ticker = str(ticker).upper().strip()
    if not ticker or not config.DAILY_DELTA_FETCH or not _uses_delta_files(ticker):
        return False
    if any(_readable(ticker, basis) for basis in _ALPACA_BASES):
        return False
    return not (daily_delta.read_meta(ticker, daily_delta.BASIS_YF) is not None
                and _readable(ticker, daily_delta.BASIS_YF))


def new_tickers(tickers: Iterable[str]) -> list[str]:
    """The new ones among `tickers`, in their order."""
    return [t for t in tickers if is_new(t)] if config.DAILY_DELTA_FETCH else []
```

`len(candidate_symbols(ticker)) == 1` is the test of `fetch._needs_alias`. It is repeated here because `marketdata` must
not import `scanning`.

- [ ] **Step 4: Run the tests; they must pass**

```bash
python scripts/dev/testrun.py file tests/marketdata/test_first_load.py
python scripts/dev/complexity_gate.py
```

Expected: 0 failed, 0 skipped; the gate prints `VERDICT: PASS`.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/marketdata/first_load.py tests/marketdata/test_first_load.py
git -c user.email=caominhgiahuy@gmail.com commit --author="caominhgiahuy@gmail.com <caominhgiahuy@gmail.com>" -m "feat(v282): one rule for tickers without a daily file"
```

### Task V282-11: The refresher loads new tickers

**Model:** sonnet — a background thread in the refresher: it must never block the quote loop or reach it with an error.

**Files:**
- Create: `swingbot/refresher/first_load_job.py`
- Modify: `swingbot/refresher/loop.py` (the `from swingbot.refresher import ...` line and `_inner_tick`)
- Test: `tests/refresher/test_first_load_job.py` (new; suite `refresher` owns the directory)

**Interfaces:**
- Consumes: V282-10's `first_load.is_new` and `first_load.new_tickers`; existing
  `daily_delta.delta_update(tickers, *, asker)`, `Asker.BACKGROUND`, `admin_refresh.refresher_on()`,
  `watchlist.load_watchlist()`, `events.emit`.
- Produces: `first_load_job.maybe_run(now: float | None = None) -> bool`. True when a pass was started. Event
  `refresher.job` with `job="first_load"`, `items` = tickers loaded, `outcome` `ok` or `error`, only when a pass
  tried something. No catalogue change: the four fields exist.

Decisions:
- **The whole pass runs in the thread,** the watchlist read and the file comparison included. `_inner_tick` runs
  every 5 s and serves the admin's refresh queue; it must not wait for a store or 115 file reads.
- **The switches:** the container role, `DAILY_DELTA_FETCH`, and the refresher's own kill switch
  (`ADMIN_REFRESHER`, `MARKETDATA_LAYER`), which means "no fetch". With any of them off the scan's safety net
  (V282-12) does the work.
- **A failure** is an exception or no usable file afterwards. Both lengthen the gap: 30 s, 1, 2, 4, 8, 16, then
  30 min. Between two tries the pass has nothing to do and emits nothing.
- **yfinance in this process is allowed.** "No new in-process yfinance" is about the bot; the refresher has its own
  download lock, which serialises this thread with the quote step.

- [ ] **Step 1: Write the failing tests**

Create `tests/refresher/test_first_load_job.py`:

```python
"""v282: the refresher makes the first daily fetch of new watchlist tickers."""
import threading
from types import SimpleNamespace

import pytest

from swingbot import config
from swingbot.core.infra import event_catalogue, events
from swingbot.core.marketdata.shared.kinds import Asker
from swingbot.refresher import first_load_job as job, housekeeping, loop


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def env(monkeypatch):
    """The refresher role with both switches on, passes run inline, files faked:
    `files` holds the loaded tickers, `broken` those whose fetch writes nothing."""
    e = SimpleNamespace(clock=Clock(), watchlist=["AAA", "BBB"], files=set(), broken=set(),
                        asked=[], events=[])
    monkeypatch.setattr(config, "PROCESS_ROLE", "refresher")
    monkeypatch.setattr(config, "DAILY_DELTA_FETCH", True)
    monkeypatch.setattr(config, "ADMIN_REFRESHER", "on")
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    monkeypatch.setattr(job, "_clock", e.clock)
    monkeypatch.setattr(job, "_last_check", None)
    monkeypatch.setattr(job, "_thread", None)
    monkeypatch.setattr(job, "_retry", {})
    monkeypatch.setattr(job, "_watchlist", lambda: list(e.watchlist))
    monkeypatch.setattr(job, "_start", lambda target: target())
    monkeypatch.setattr(job.first_load, "is_new", lambda t: t not in e.files)
    monkeypatch.setattr(job.first_load, "new_tickers", lambda ts: [t for t in ts if t not in e.files])

    def delta_update(tickers, *, asker):
        e.asked.append((tuple(tickers), asker))
        e.files |= set(tickers) - e.broken
    monkeypatch.setattr(job.daily_delta, "delta_update", delta_update)

    def emit(name, **fields):
        assert event_catalogue.problem(name, fields) is None
        e.events.append((name, fields))
    monkeypatch.setattr(events, "emit", emit)
    return e


def _tick(env, seconds=0.0):
    env.clock.now += seconds
    return job.maybe_run()


def _asked(env):
    return [tickers[0] for tickers, _asker in env.asked]


def test_new_tickers_load_one_at_a_time_at_the_background_tier(env):
    assert _tick(env) is True
    assert env.asked == [(("AAA",), Asker.BACKGROUND), (("BBB",), Asker.BACKGROUND)]
    [(name, fields)] = env.events
    assert name == "refresher.job"
    assert (fields["job"], fields["outcome"], fields["items"]) == ("first_load", "ok", 2)


def test_it_compares_every_30_seconds_and_is_silent_with_nothing_to_load(env):
    env.files |= {"AAA", "BBB"}
    assert [_tick(env), _tick(env, 29.0), _tick(env, 1.0)] == [True, False, True]
    assert env.asked == [] and env.events == []
    env.watchlist.append("CCC")
    _tick(env, 30.0)
    assert _asked(env) == ["CCC"]


@pytest.mark.parametrize("key, value", [
    ("PROCESS_ROLE", "bot"), ("PROCESS_ROLE", "local"), ("DAILY_DELTA_FETCH", False),
    ("ADMIN_REFRESHER", "off"), ("MARKETDATA_LAYER", "off")])
def test_only_the_refresher_with_its_switches_on(env, monkeypatch, key, value):
    monkeypatch.setattr(config, key, value)
    assert _tick(env) is False and env.asked == []


def test_a_switch_off_during_a_pass_stops_before_the_next_ticker(env, monkeypatch):
    real = job.daily_delta.delta_update

    def then_off(tickers, *, asker):
        real(tickers, asker=asker)
        monkeypatch.setattr(config, "ADMIN_REFRESHER", "off")
    monkeypatch.setattr(job.daily_delta, "delta_update", then_off)
    _tick(env)
    assert _asked(env) == ["AAA"]


def test_a_failing_ticker_waits_longer_each_time_up_to_30_minutes(env):
    env.watchlist, env.broken = ["BAD"], {"BAD"}
    tried = []
    for _ in range(600):                       # five hours of 30 s comparisons
        before = len(env.asked)
        _tick(env, 30.0)
        if len(env.asked) > before:
            tried.append(env.clock.now)
    gaps = [b - a for a, b in zip(tried, tried[1:])]
    assert gaps[:7] == [30.0, 60.0, 120.0, 240.0, 480.0, 960.0, 1800.0]
    assert set(gaps[7:]) == {1800.0}
    assert all(f["outcome"] == "error" and f["items"] == 0 for _n, f in env.events)


def test_a_failing_ticker_never_stops_the_others(env, monkeypatch):
    real = job.daily_delta.delta_update

    def boom(tickers, *, asker):
        if tickers == ["AAA"]:
            raise RuntimeError("provider down")
        real(tickers, asker=asker)
    monkeypatch.setattr(job.daily_delta, "delta_update", boom)
    _tick(env)
    assert env.files == {"BBB"}
    assert env.events[0][1]["outcome"] == "error" and env.events[0][1]["items"] == 1


def test_a_ticker_removed_and_added_again_is_tried_at_once(env):
    env.watchlist, env.broken = ["BAD"], {"BAD"}
    for _ in range(8):
        _tick(env, 30.0)
    assert job._retry["BAD"][0] > 30.0
    env.watchlist = []
    _tick(env, 30.0)
    assert job._retry == {}
    env.watchlist, env.broken = ["BAD"], set()
    _tick(env, 30.0)
    assert env.files == {"BAD"} and job._retry == {}


def test_an_unreadable_watchlist_is_retried_at_the_next_comparison(env, monkeypatch):
    def down():
        raise RuntimeError("db down")
    monkeypatch.setattr(job, "_watchlist", down)
    assert _tick(env) is True and env.asked == []
    monkeypatch.setattr(job, "_watchlist", lambda: ["AAA"])
    _tick(env, 30.0)
    assert env.files == {"AAA"}


@pytest.fixture
def real_start():
    return job._start


def test_one_pass_at_a_time_and_the_loop_never_waits_for_it(real_start, env, monkeypatch):
    release, entered = threading.Event(), threading.Event()

    def slow(tickers, *, asker):
        entered.set()
        assert release.wait(5)
        env.files |= set(tickers)
    monkeypatch.setattr(job.daily_delta, "delta_update", slow)
    monkeypatch.setattr(job, "_start", real_start)
    assert _tick(env) is True                  # returns while the download runs
    thread = job._thread
    try:
        assert entered.wait(5) and thread.daemon
        assert _tick(env, 300.0) is False      # due, but the pass still runs
    finally:
        release.set()
        thread.join(5)
    assert env.files == {"AAA", "BBB"}
    assert _tick(env) is True
    job._thread.join(5)


def test_a_thread_that_cannot_start_never_reaches_the_loop(env, monkeypatch):
    def no_thread(target):
        raise RuntimeError("can't start new thread")
    monkeypatch.setattr(job, "_start", no_thread)
    assert _tick(env) is False


def test_the_refresher_loop_calls_it_on_every_inner_tick(monkeypatch):
    calls = []
    monkeypatch.setattr(loop.snapshot_job, "poll_prebuilt", lambda: calls.append("prebuilt"))
    monkeypatch.setattr(job, "maybe_run", lambda: calls.append("first_load"))
    monkeypatch.setattr(housekeeping, "maybe_run", lambda: calls.append("housekeeping"))
    loop._inner_tick()
    assert calls == ["prebuilt", "first_load", "housekeeping"]
```

- [ ] **Step 2: Run them; they must fail**

Run: `python scripts/dev/testrun.py file tests/refresher/test_first_load_job.py`
Expected: a collection error, `ImportError: cannot import name 'first_load_job'`.

- [ ] **Step 3: Write the job**

Create `swingbot/refresher/first_load_job.py`:

```python
"""v282: the refresher makes the first full daily fetch of new watchlist tickers.

Every CHECK_EVERY_S one background thread compares the watchlist with the daily
files and fetches what is missing, one ticker at a time, through `delta_update`
at the BACKGROUND budget tier. So 40 added tickers neither slow a scan nor delay
the refresher's own quotes. There is no stored queue: a removed ticker is simply
not in the next comparison, and a restart begins with a fresh one.

A ticker that stays without a file is retried after 30 s, then 1, 2, 4 ... and at
most 30 minutes. If this job never runs, the scan's own safety net fetches the
ticker (`scanning/warming.py`).

The thread is a daemon, so a container stop does not wait for a download. The CSV
is written atomically under the daily lease, as by every other writer.
"""
from __future__ import annotations

import logging
import threading
import time

from swingbot import config
from swingbot.core.infra import events
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.marketdata import daily_delta, first_load
from swingbot.core.marketdata.shared import admin_refresh
from swingbot.core.marketdata.shared.kinds import Asker

log = logging.getLogger(__name__)

CHECK_EVERY_S = 30.0
RETRY_FIRST_S = 30.0
RETRY_MAX_S = 1800.0

_clock = time.monotonic          # tests pin this one name
_last_check: float | None = None
_thread: threading.Thread | None = None
#: ticker -> (gap before the next try, when it is due). Only the pass touches it.
_retry: dict[str, tuple[float, float]] = {}


def _enabled() -> bool:
    return (getattr(config, "PROCESS_ROLE", "local") == "refresher"
            and bool(config.DAILY_DELTA_FETCH) and admin_refresh.refresher_on())


def _watchlist() -> list[str]:
    from swingbot.core.marketdata import watchlist
    return watchlist.load_watchlist()


def _due(now: float) -> list[str]:
    """The new tickers whose retry gap is over; forgets tickers no longer new."""
    new = first_load.new_tickers(_watchlist())
    for gone in set(_retry) - set(new):
        del _retry[gone]
    return [t for t in new if t not in _retry or _retry[t][1] <= now]


def _load(ticker: str) -> bool:
    """One full fetch. False when the ticker still has no usable file."""
    try:
        daily_delta.delta_update([ticker], asker=Asker.BACKGROUND)
        loaded = not first_load.is_new(ticker)
    except Exception as exc:  # noqa: BLE001 - one ticker never stops the others
        swallowed(log, "ops.refresher.first_load_ticker", exc, "first load of %s failed: %s",
                  ticker, exc, level=logging.WARNING)
        loaded = False
    if loaded:
        _retry.pop(ticker, None)
        return True
    gap = min(_retry[ticker][0] * 2, RETRY_MAX_S) if ticker in _retry else RETRY_FIRST_S
    _retry[ticker] = (gap, _clock() + gap)
    log.warning("first load of %s left no usable file; next try in %.0f s", ticker, gap)
    return False


def _load_all(tickers: list[str]) -> None:
    started, tried, loaded = _clock(), 0, 0
    for ticker in tickers:
        if not _enabled():       # switched off while the pass ran
            break
        tried += 1
        loaded += _load(ticker)
    if not tried:
        return
    log.info("first load: %d of %d new ticker(s) loaded", loaded, tried)
    events.emit("refresher.job", job="first_load", duration_s=round(_clock() - started, 3),
                outcome="ok" if loaded == tried else "error", items=loaded)


def _run_pass() -> None:
    try:
        _load_all(_due(_clock()))
    except Exception as exc:  # noqa: BLE001 - the next comparison is 30 s away
        swallowed(log, "ops.refresher.first_load", exc, level=logging.WARNING)


def _start(target) -> threading.Thread:
    thread = threading.Thread(target=target, name="first-load", daemon=True)
    thread.start()
    return thread


def maybe_run(now: float | None = None) -> bool:
    """Start a pass when one is due; True when it started. Only in the refresher
    container, called from its loop under `lock.single_instance()`. `now` is in
    `time.monotonic()` seconds. Never raises and never waits for the pass."""
    global _last_check, _thread
    try:
        if not _enabled() or (_thread is not None and _thread.is_alive()):
            return False
        now = _clock() if now is None else now
        if _last_check is not None and now - _last_check < CHECK_EVERY_S:
            return False
        _last_check = now
        _thread = _start(_run_pass)
        return True
    except Exception as exc:  # noqa: BLE001 - the refresher's loop goes on
        swallowed(log, "ops.refresher.first_load_start", exc, level=logging.WARNING)
        return False
```

- [ ] **Step 4: Call it from the loop**

In `swingbot/refresher/loop.py` add `first_load_job` to the `from swingbot.refresher import ...` line, after
`benchmarks`. In `_inner_tick`, outside the `try`, directly above `housekeeping.maybe_run()`:

```python
    first_load_job.maybe_run()    # v282: the first load of new tickers, in its own thread
```

Change the docstring's last sentence to "All run only under the lock (``_serve``)."

- [ ] **Step 5: Run the tests; they must pass**

```bash
for t in tests/refresher/test_first_load_job.py tests/refresher/test_loop.py \
         tests/refresher/test_refresher_events.py tests/refresher/test_housekeeping.py \
         tests/infra/test_swallowed_ratchet.py; do
  python scripts/dev/testrun.py file "$t" || break
done
python scripts/dev/complexity_gate.py
```

Expected: 0 failed; the gate prints `VERDICT: PASS`. The ratchet test also checks that the three new tags
(`ops.refresher.first_load_ticker`, `ops.refresher.first_load`, `ops.refresher.first_load_start`) are unique.

- [ ] **Step 6: Commit**

```bash
git add swingbot/refresher/first_load_job.py swingbot/refresher/loop.py tests/refresher/test_first_load_job.py
git -c user.email=caominhgiahuy@gmail.com commit --author="caominhgiahuy@gmail.com <caominhgiahuy@gmail.com>" -m "feat(v282): the refresher loads the history of new tickers"
```

### Task V282-12: What a scan leaves out

**Model:** sonnet — pure bookkeeping with a clock; the edge cases are all in the tests.

**Files:**
- Create: `swingbot/core/scanning/warming.py`
- Test: `tests/scanning/test_warming.py` (new; suite `scanning` owns it through `test_[!abceis]*.py`)

**Interfaces:**
- Consumes: V282-10's `first_load.new_tickers`.
- Produces, for V282-13:
  - `warming.NET_AFTER_S = 900.0`, `warming.NET_PER_SCAN = 2`
  - `warming.Admission(ready: list[str], warming: tuple[str, ...])`, frozen; `ready` keeps the caller's order,
    `warming` is sorted
  - `warming.admit(tickers, *, watchlist: set[str], open_tickers: Callable[[], set[str]], now: float | None = None) -> Admission`
  - `warming.without_new(tickers, *, watchlist, open_tickers) -> list[str]`
  - `warming.reset() -> None` for tests

Decisions:
- `open_tickers` is a function, so a scan without a new ticker, which is nearly every scan, makes no store read.
- The wait of a ticker starts at the first scan that leaves it out and ends when it is no longer waiting: loaded,
  removed, or held by an open trade. Added again, it starts from zero (Review Focus 4).
- An inline attempt restarts the wait (Handoff 9, Review Focus 3). Among equal waits the caller's order decides.
- On an error everything is ready, so the scan does what it does today.

- [ ] **Step 1: Write the failing tests**

Create `tests/scanning/test_warming.py`:

```python
"""v282: a scan leaves new tickers out until their history is loaded."""
import pytest

from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.scanning import warming

NET = warming.NET_AFTER_S


@pytest.fixture(autouse=True)
def new(monkeypatch):
    """The tickers without a daily file; tests change the set."""
    tickers = set()
    monkeypatch.setattr(warming.first_load, "new_tickers", lambda ts: [t for t in ts if t in tickers])
    warming.reset()
    yield tickers
    warming.reset()


def _admit(tickers, now=0.0, watchlist=None, held=()):
    return warming.admit(tickers, watchlist=set(tickers if watchlist is None else watchlist),
                         open_tickers=lambda: set(held), now=now)


def test_new_tickers_are_left_out_and_the_order_is_kept(new):
    new |= {"ZNEW", "ANEW"}
    got = _admit(["MSFT", "ZNEW", "AAPL", "ANEW"])
    assert got == warming.Admission(["MSFT", "AAPL"], ("ANEW", "ZNEW"))


def test_without_a_new_ticker_no_trade_is_read():
    got = warming.admit(["AAPL"], watchlist={"AAPL"}, open_tickers=lambda: pytest.fail("store read"))
    assert got == warming.Admission(["AAPL"], ())


def test_every_ticker_can_be_warming(new):
    new |= {"A", "B"}
    assert _admit(["B", "A"]) == warming.Admission([], ("A", "B"))


def test_an_open_trade_or_a_symbol_off_the_watchlist_is_fetched_inline(new):
    new |= {"HELD", "EXTRA", "NEW"}
    got = _admit(["HELD", "EXTRA", "NEW"], watchlist={"HELD", "NEW"}, held={"HELD"})
    assert got == warming.Admission(["HELD", "EXTRA"], ("NEW",))


def test_it_joins_the_first_scan_after_its_file_exists(new):
    new.add("NEW")
    assert _admit(["NEW"]).warming == ("NEW",)
    new.clear()
    assert _admit(["NEW"], now=60.0) == warming.Admission(["NEW"], ())


def test_after_15_minutes_it_is_fetched_inline(new):
    new.add("NEW")
    assert _admit(["NEW"], now=0.0).ready == []
    assert _admit(["NEW"], now=NET - 1).ready == []
    assert _admit(["NEW"], now=NET).ready == ["NEW"]


def test_at_most_two_per_scan_the_longest_wait_first(new):
    new |= {"A", "B", "C", "D"}
    _admit(["D"], now=0.0)
    _admit(["D", "C", "B", "A"], now=10.0)
    assert _admit(["A", "B", "C", "D"], now=NET + 10).ready == ["A", "D"]
    assert _admit(["A", "B", "C", "D"], now=NET + 11).ready == ["B", "C"]


def test_two_tickers_that_always_fail_do_not_block_the_others(new):
    """Review focus 3: an inline try restarts that ticker's wait."""
    new |= {"BAD1", "BAD2", "GOOD1", "GOOD2"}
    tickers = ["BAD1", "BAD2", "GOOD1", "GOOD2"]
    _admit(tickers, now=0.0)
    assert _admit(tickers, now=NET).ready == ["BAD1", "BAD2"]
    assert _admit(tickers, now=NET + 300).ready == ["GOOD1", "GOOD2"]
    assert _admit(tickers, now=2 * NET - 1).ready == []
    assert _admit(tickers, now=2 * NET).ready == ["BAD1", "BAD2"]


def test_a_ticker_removed_and_added_again_waits_15_minutes_again(new):
    """Review focus 4."""
    new.add("NEW")
    _admit(["NEW", "AAPL"], now=0.0)
    _admit(["AAPL"], now=300.0)
    assert _admit(["NEW", "AAPL"], now=NET).warming == ("NEW",)
    assert _admit(["NEW", "AAPL"], now=2 * NET - 1).warming == ("NEW",)
    assert _admit(["NEW", "AAPL"], now=2 * NET).ready == ["NEW", "AAPL"]


def test_the_repeat_crawl_follows_the_rule_and_never_moves_the_waits(new):
    new |= {"NEW", "HELD", "EXTRA"}
    tickers = ("AAPL", "NEW", "HELD", "EXTRA")

    def repeat():
        return warming.without_new(tickers, watchlist={"AAPL", "NEW", "HELD"}, open_tickers=lambda: {"HELD"})
    assert repeat() == ["AAPL", "HELD", "EXTRA"]
    assert warming._waiting_since == {}
    _admit(list(tickers), now=0.0, held={"HELD"}, watchlist={"AAPL", "NEW", "HELD"})
    waits = dict(warming._waiting_since)
    assert repeat() == ["AAPL", "HELD", "EXTRA"] and warming._waiting_since == waits


@pytest.mark.parametrize("broken", ["files", "trades"])
def test_on_an_error_everything_is_ready_and_it_is_counted(new, monkeypatch, broken):
    def boom(*_a):
        raise OSError("down")
    new.add("NEW")
    if broken == "files":
        monkeypatch.setattr(warming.first_load, "new_tickers", boom)
    held = boom if broken == "trades" else set
    swallowed_mod.reset()
    assert warming.admit(["AAPL", "NEW"], watchlist={"NEW"}, open_tickers=held) == \
        warming.Admission(["AAPL", "NEW"], ())
    assert warming.without_new(["AAPL", "NEW"], watchlist={"NEW"}, open_tickers=held) == ["AAPL", "NEW"]
    counts = swallowed_mod.snapshot()
    assert counts["scan.warming.admit"]["count"] == counts["scan.warming.without_new"]["count"] == 1
```

- [ ] **Step 2: Run them; they must fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_warming.py`
Expected: a collection error, `ImportError: cannot import name 'warming'`.

- [ ] **Step 3: Write the module**

Create `swingbot/core/scanning/warming.py`:

```python
"""v282: which tickers a scan leaves out because their history is still loading.

A new watchlist ticker has no daily file yet (`marketdata/first_load.py`). Its
first fetch is slow, so the refresher makes it and the scan goes on without the
ticker. It is taken out before the crawl, so it counts as neither a failed nor an
empty ticker anywhere. Fetched inline all the same:

- a ticker with an open trade: its stop must be watched;
- a ticker that is not on the watchlist: the refresher never loads it;
- the safety net: NET_AFTER_S after a scan first left a ticker out, at most
  NET_PER_SCAN per scan, the longest wait first. An attempt restarts that
  ticker's wait, so two tickers that always fail cannot keep the others out.

The waits live in this process only: a restart starts them again. Both lanes call
in here under `scan_run._scan_lock`, so there is no lock of its own.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Callable, Iterable

from swingbot.core.infra.swallowed import swallowed
from swingbot.core.marketdata import first_load

log = logging.getLogger(__name__)

NET_AFTER_S = 900.0
NET_PER_SCAN = 2

_waiting_since: dict[str, float] = {}


@dataclass(frozen=True)
class Admission:
    ready: list[str]               # crawl these, in the caller's order
    warming: tuple[str, ...]       # left out of this scan, sorted


def reset() -> None:
    """Forget every wait (tests)."""
    _waiting_since.clear()


def _left_out(tickers: Iterable[str], watchlist: set[str],
              open_tickers: Callable[[], set[str]]) -> list[str]:
    """New watchlist tickers without an open trade. `open_tickers` is a store
    read, so it is asked only when there is a new ticker."""
    new = [t for t in first_load.new_tickers(tickers) if t in watchlist]
    if not new:
        return []
    held = open_tickers()
    return [t for t in new if t not in held]


def _net(waiting: list[str], now: float) -> set[str]:
    """Advance the waits; the tickers this scan fetches inline after all."""
    for gone in set(_waiting_since) - set(waiting):   # loaded or removed: a later add starts again
        del _waiting_since[gone]
    for ticker in waiting:
        _waiting_since.setdefault(ticker, now)
    overdue = sorted((t for t in waiting if now - _waiting_since[t] >= NET_AFTER_S),
                     key=_waiting_since.__getitem__)[:NET_PER_SCAN]
    for ticker in overdue:
        _waiting_since[ticker] = now
    if overdue:
        log.warning("New tickers: %s still without history after %.0f min -- fetching inline "
                    "(is the refresher running?)", ", ".join(overdue), NET_AFTER_S / 60)
    return set(overdue)


def admit(tickers: Iterable[str], *, watchlist: set[str], open_tickers: Callable[[], set[str]],
          now: float | None = None) -> Admission:
    """Split a base scan's tickers. Call it once per scan: it moves the waits.
    `now` is in `time.monotonic()` seconds. On any error everything is ready."""
    tickers = list(tickers)
    try:
        waiting = _left_out(tickers, watchlist, open_tickers)
        out = set(waiting) - _net(waiting, time.monotonic() if now is None else now)
    except Exception as exc:
        swallowed(log, "scan.warming.admit", exc,
                  "New-ticker check failed (%s) -- scanning every ticker", exc)
        return Admission(tickers, ())
    return Admission([t for t in tickers if t not in out], tuple(sorted(out)))


def without_new(tickers: Iterable[str], *, watchlist: set[str],
                open_tickers: Callable[[], set[str]]) -> list[str]:
    """The same rule for a repeat crawl, without the safety net; never moves the
    waits. On any error the whole list."""
    tickers = list(tickers)
    try:
        out = set(_left_out(tickers, watchlist, open_tickers))
    except Exception as exc:
        swallowed(log, "scan.warming.without_new", exc,
                  "New-ticker check failed (%s) -- crawling every ticker", exc)
        return tickers
    return [t for t in tickers if t not in out]
```

- [ ] **Step 4: Run the tests; they must pass**

```bash
python scripts/dev/testrun.py file tests/scanning/test_warming.py
python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py
python scripts/dev/complexity_gate.py
```

Expected: 0 failed, 0 skipped; the gate prints `VERDICT: PASS`.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/warming.py tests/scanning/test_warming.py
git -c user.email=caominhgiahuy@gmail.com commit --author="caominhgiahuy@gmail.com <caominhgiahuy@gmail.com>" -m "feat(v282): a scan can leave out tickers that are still loading"
```

### Task V282-13: The scan and the SHORT lane admit tickers

**Model:** opus — changes what the live scan and the kill switch count, in the scan's largest function.

**Files:**
- Modify: `swingbot/core/scanning/scan_run.py` (the `from . import (...)` block, new helpers below `_scan_tickers`,
  two places in `_sync_run_scan`)
- Modify: `swingbot/core/scanning/short_run.py` (`_lane_inputs`, one line)
- Test: `tests/scanning/test_new_tickers_scan.py` (new; suite `scanning`), `tests/scanning/test_crawl_delta_path.py`
  (cases added at the end; no existing test changes)

**Interfaces:**
- Consumes: V282-12's `warming.admit`, `warming.without_new`, `warming.Admission`.
- Produces:
  - `scan_run._admit_tickers(tickers: list) -> warming.Admission`
  - telemetry row: new `warming` (sorted list, `[]` when none); `tickers` counts only the scanned ones. V282-1's
    report and V282-14 read both. `scan.finished` picks its five fields by name and does not change.

**Before you start:** V282-5b and V282-8 have edited both files. Find the anchors by the quoted text, not by line.

Decisions:
- `_size_frame_cache(tickers)` stays **above** the admission, with the whole list: both caches are then already big
  enough when the new tickers join.
- In `_sync_run_scan` the name `tickers` is bound to the ready ones. So every later use (crawl, quotes, sector ETFs,
  breadth, `_kill_watch_for`, `errors`, `_provider_health_fields`, progress) follows without an edit or a branch.
- The SHORT lane crawls without new tickers but passes the whole `base_tickers` on, so that a new base ticker never
  becomes a SHORT extra.
- `_crawl_latest_data` itself does not change. Whoever calls it directly (SHORT extras, stranded trades, heat-gate
  frames, the outlook) fetches a new symbol inline, as today. That is the spec's caller table.

- [ ] **Step 1: Write the failing tests**

Create `tests/scanning/test_new_tickers_scan.py`:

```python
"""v282: a base scan and the SHORT lane with tickers whose history is still loading.

`env` fakes the files (`env.new` = tickers without one), the crawl and the stores, so
no test here needs a database or the network."""
import logging
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from swingbot import config
from swingbot.core.edge import throttle
from swingbot.core.marketdata import universe
from swingbot.core.scanning import analyze, fetch, scan_run, short_run, warming

END = pd.Timestamp("2026-09-18")
KNOWN = [f"K{i:03d}" for i in range(115)]
ADDED = [f"N{i:02d}" for i in range(40)]


def frame(n=260):
    close = np.linspace(100.0, 110.0, n)
    return pd.DataFrame({"Open": close, "High": close, "Low": close, "Close": close, "Volume": 1e6},
                        index=pd.bdate_range(end=END, periods=n))


@pytest.fixture
def env(monkeypatch, tmp_path):
    e = SimpleNamespace(watchlist=list(KNOWN), new=set(), held=set(), dead=set(),
                        crawled=[], rows=[], analysed=[], kills=[])
    one = frame()
    warming.reset()
    monkeypatch.setattr(warming.first_load, "new_tickers", lambda ts: [t for t in ts if t in e.new])

    def crawl(tickers, progress=None):
        """An inline fetch ends "new", unless the provider has nothing for the ticker."""
        e.crawled.append(list(tickers))
        e.new -= set(tickers) - e.dead
        return {t: one for t in tickers if t not in e.dead}

    real_scan_one = analyze._scan_one

    def scan_one(ticker, df, *a, **k):
        """The real empty result; only a missing frame counts as failed data."""
        e.analysed.append(ticker)
        return dict(real_scan_one(ticker, None, *a, **k), data_quality_failed=df is None)
    open_trades = SimpleNamespace(get_trades=lambda **k: [{"ticker": t} for t in sorted(e.held)])

    monkeypatch.setattr(config, "SCAN_UNIVERSE", "watchlist")
    monkeypatch.setattr(scan_run, "_reload_config_before_scan", lambda: {})
    monkeypatch.setattr(scan_run, "load_watchlist", lambda: list(e.watchlist))
    monkeypatch.setattr(scan_run, "trade_log", open_trades)
    monkeypatch.setattr(scan_run, "TradeLog", lambda: open_trades)
    monkeypatch.setattr(scan_run, "load_account_config", lambda: {})
    monkeypatch.setattr(scan_run, "_maybe_run_strategy_pass", lambda **k: {})
    monkeypatch.setattr(scan_run, "_shock_state_for_pass", lambda **k: None)
    monkeypatch.setattr(analyze.runstate, "is_stop_requested", lambda: False)
    monkeypatch.setattr(scan_run, "_kill_inputs", lambda spy_df: (0.0, 0.0))
    monkeypatch.setattr(scan_run.heat_mod, "open_heat", lambda *a: 0.0)
    monkeypatch.setattr(scan_run.rs_factors, "RS_CACHE_PATH", str(tmp_path / "rs_cache.json"))
    monkeypatch.setattr(scan_run.telemetry, "log_scan_telemetry", e.rows.append)
    monkeypatch.setattr(scan_run.telemetry, "scan_slowdown", lambda: False)
    monkeypatch.setattr(throttle, "set_kill", lambda on, reason="manual": e.kills.append(reason) or {})
    monkeypatch.setattr(analyze, "_scan_one", scan_one)
    monkeypatch.setattr(fetch, "_crawl_latest_data", crawl)
    monkeypatch.setattr(fetch, "_fetch_live_prices", lambda *a: {})
    monkeypatch.setattr(fetch, "_fetch_frames", lambda symbols: {})
    monkeypatch.setattr(fetch, "_daily_frame_for", lambda ticker: one)
    monkeypatch.setattr(fetch, "_sector_etfs_for_tickers", lambda tickers: ({}, []))
    yield e
    warming.reset()


def _scan(env):
    scan_run._sync_run_scan("all", False)
    return env.rows[-1]


def test_forty_added_tickers_are_left_out_and_harm_no_health_figure(env):
    env.watchlist += ADDED
    env.new |= set(ADDED)
    row = _scan(env)
    assert env.crawled == [KNOWN] and sorted(env.analysed) == KNOWN
    assert row["warming"] == ADDED and row["tickers"] == 115
    assert (row["errors"], row["data_skips"], row["empty_symbols"], row["empty_rate"]) == (0, 0, 0, 0.0)
    assert env.kills == []


def test_the_same_forty_as_failed_fetches_would_engage_the_kill_switch(env):
    """Why they leave before the crawl: 40 of 155 is above the 20 % limit."""
    env.watchlist += ADDED
    env.dead |= set(ADDED)                       # not "new" here, only without data
    row = _scan(env)
    assert row["tickers"] == 155 and row["warming"] == [] and row["errors"] == 40
    assert env.kills == ["26% of universe failed data quality"]


def test_warming_tickers_cannot_dilute_a_real_outage(env):
    """They count in neither side: 24 of 115 failed is above 20 %, 24 of 155 is not."""
    env.watchlist += ADDED
    env.new |= set(ADDED)
    env.dead |= set(KNOWN[:24])
    assert _scan(env)["data_skips"] == 24
    assert env.kills == ["21% of universe failed data quality"]


def test_an_open_trade_is_fetched_inline(env):
    env.watchlist = ["AAA", "HELD", "NEW"]
    env.new |= {"HELD", "NEW"}
    env.held.add("HELD")
    row = _scan(env)
    assert env.crawled == [["AAA", "HELD"]] and row["warming"] == ["NEW"]


def test_a_scan_universe_extra_is_fetched_inline(env, monkeypatch):
    monkeypatch.setattr(config, "SCAN_UNIVERSE", "sp500")
    monkeypatch.setattr(scan_run.universe, "universe_symbols", lambda name: ["AAA", "EXTRA"])
    env.watchlist = ["AAA", "NEW"]
    env.new |= {"EXTRA", "NEW"}
    row = _scan(env)
    assert env.crawled == [["AAA", "EXTRA"]] and row["warming"] == ["NEW"]


def test_the_safety_net_fetches_it_after_15_minutes(env, monkeypatch):
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr(warming, "time", SimpleNamespace(monotonic=lambda: clock.now))
    env.watchlist = ["AAA", "NEW"]
    env.new.add("NEW")
    assert _scan(env)["warming"] == ["NEW"]
    clock.now = warming.NET_AFTER_S
    assert _scan(env)["warming"] == [] and env.crawled[-1] == ["AAA", "NEW"]


def test_a_scan_with_every_ticker_warming_ends_cleanly_and_warns(env, caplog):
    env.watchlist, env.new = ["N1", "N2"], {"N1", "N2"}
    with caplog.at_level(logging.INFO, logger=scan_run.log.name):
        row = _scan(env)
    assert row["tickers"] == 0 and row["warming"] == ["N1", "N2"]
    assert (row["errors"], row["empty_rate"], row["provider_fallback_rate"]) == (0, None, None)
    assert env.crawled == [[]] and env.kills == []
    [record] = [r for r in caplog.records if r.getMessage().startswith("New tickers:")]
    assert record.levelno == logging.WARNING and "2 of 2 left out" in record.getMessage()


def test_an_unreadable_watchlist_means_nothing_is_left_out(env, monkeypatch):
    """Without the watchlist the scan cannot tell who loads a ticker: fetch inline."""
    def down():
        raise RuntimeError("db down")
    monkeypatch.setattr(config, "SCAN_UNIVERSE", "sp500")
    monkeypatch.setattr(scan_run, "load_watchlist", down)
    env.new.add("NEW")
    assert scan_run._admit_tickers(["AAA", "NEW"]) == warming.Admission(["AAA", "NEW"], ())
    assert scan_run._without_new_tickers(("AAA", "NEW")) == ["AAA", "NEW"]


# --- the SHORT lane ---------------------------------------------------------------------

def test_the_short_lane_leaves_them_out_of_its_crawl_but_not_of_the_base_list(env, monkeypatch):
    """A new base ticker stays the base lane's symbol: it never becomes a SHORT extra."""
    env.watchlist = ["AAA", "HELD", "NEW"]
    env.new |= {"HELD", "NEW"}
    env.held.add("HELD")
    seen = {}
    monkeypatch.setattr(universe, "short_snapshot", lambda day, live: None)
    monkeypatch.setattr(short_run, "_crawl_extra",
                        lambda snapshot, base, funnel=None: seen.setdefault("extra", list(base)) and {})

    def candidates(base, **k):
        seen["candidates"] = list(base)
        return []
    monkeypatch.setattr(scan_run, "build_extra_candidates", candidates)
    short_run._lane_inputs(tuple(scan_run._scan_tickers()), scan_run._short_now())
    assert env.crawled == [["AAA", "HELD"]]
    assert seen == {"extra": ["AAA", "HELD", "NEW"], "candidates": ["AAA", "HELD", "NEW"]}


def test_the_lanes_other_crawls_still_fetch_a_new_symbol_inline(env, monkeypatch):
    """Heat-gate frames and stranded trades: their symbols are never left out."""
    env.new |= {"BOOK", "OLD"}
    env.held |= {"BOOK"}
    monkeypatch.setattr(short_run, "trade_log", scan_run.trade_log)
    monkeypatch.setattr(scan_run, "PlanStore", lambda: SimpleNamespace(open_plans=lambda: []))
    assert set(short_run._with_book_frames({})) == {"BOOK"}
    monkeypatch.setattr(short_run, "_open_extra_tickers", lambda base: ["OLD"])
    monkeypatch.setattr(analyze, "monitor_open_only", lambda t, df, live=None: ([], []))
    ctx = SimpleNamespace(newly_closed=[], near_close=[])
    short_run._monitor_stranded((), set(), {}, {}, ctx)
    assert env.crawled == [["BOOK"], ["OLD"]]
```

In `tests/scanning/test_crawl_delta_path.py` add `warming` to the `from swingbot.core.scanning import ...` line, add
`from swingbot.core.marketdata.shared.kinds import Asker`, and append:

```python
# -- v282: a cold ticker reaches the crawl only when the scan admits it ------------------


def _base_crawl(tickers, now, held=()):
    """The base lane's two steps: admit, then crawl what is ready."""
    got = warming.admit(tickers, watchlist=set(tickers), open_tickers=lambda: set(held), now=now)
    return got.warming, scan_engine._crawl_latest_data(got.ready)


@pytest.fixture
def no_waits():
    warming.reset()
    yield
    warming.reset()


def test_a_new_ticker_costs_the_crawl_nothing_until_the_refresher_has_loaded_it(market, no_waits):
    scan_engine._crawl_latest_data(["MSFT"])
    market.calls.clear()
    left_out, frames = _base_crawl(["MSFT", "AAPL"], now=0.0)
    assert left_out == ("AAPL",) and list(frames) == ["MSFT"]
    assert [c[0] for c in market.calls] == ["window"]                   # no full history fetch

    dd.delta_update(["AAPL"], asker=Asker.BACKGROUND)                   # the refresher's job
    market.calls.clear()
    left_out, frames = _base_crawl(["MSFT", "AAPL"], now=60.0)
    assert left_out == () and set(frames) == {"MSFT", "AAPL"}
    assert [c[0] for c in market.calls] == ["window"]


def test_a_ticker_alpaca_does_not_serve_leaves_the_waiting_list_too(market, no_waits):
    market.missing.add(("full", dd.BASIS_ALPACA))
    assert _base_crawl(["AAPL"], now=0.0)[0] == ("AAPL",)
    dd.delta_update(["AAPL"], asker=Asker.BACKGROUND)
    left_out, frames = _base_crawl(["AAPL"], now=60.0)
    assert left_out == () and frames["AAPL"].attrs["source"] == "yfinance-fallback"


@pytest.mark.parametrize("held, now", [({"AAPL"}, 0.0), ((), warming.NET_AFTER_S)])
def test_an_open_trade_and_an_overdue_ticker_are_full_fetched_inline(market, no_waits, held, now):
    if not held:
        _base_crawl(["AAPL"], now=0.0)
    left_out, frames = _base_crawl(["AAPL"], now=now, held=held)
    assert left_out == () and frames["AAPL"].attrs["source"] == "alpaca"
    assert os.path.exists(dd.cache_file("AAPL", dd.BASIS_ALPACA))
```

- [ ] **Step 2: Run them; they must fail**

```bash
python scripts/dev/testrun.py file tests/scanning/test_new_tickers_scan.py
python scripts/dev/testrun.py file tests/scanning/test_crawl_delta_path.py
```

Expected: in the first file nine cases fail, on the crawled list, on `KeyError: 'warming'` or on the missing
`_admit_tickers`; `test_the_lanes_other_crawls_still_fetch_a_new_symbol_inline` passes, because it
pins today's behaviour. The second file passes already: its new cases prove V282-10 and V282-12 against the real crawl.

- [ ] **Step 3: Add the helpers to `scan_run.py`**

Add `warming` at the end of the `from . import (alert_timing, analyze, ..., telemetry)` block. Below `_scan_tickers`:

```python
def _open_trade_tickers() -> set[str]:
    return {t["ticker"] for t in trade_log.get_trades(status="open", limit=None) if t.get("ticker")}


def _watchlist_part(tickers) -> set[str]:
    """The tickers the refresher loads: the watchlist, never the SCAN_UNIVERSE extras.
    Empty when the store cannot be read, so that every new ticker is fetched inline."""
    if config.SCAN_UNIVERSE == "watchlist":
        return set(tickers)
    try:
        return set(load_watchlist())
    except Exception as exc:
        swallowed(log, "scan.run_scan.watchlist_part", exc,
                  "Watchlist unreadable (%s) -- new tickers are fetched in this scan", exc)
        return set()


def _admit_tickers(tickers: list) -> warming.Admission:
    """v282: this scan's tickers without the new ones whose history the refresher
    is still loading. Once per base scan: it moves the safety net's waits."""
    admission = warming.admit(tickers, watchlist=_watchlist_part(tickers),
                              open_tickers=_open_trade_tickers)
    if admission.warming:
        log.log(logging.INFO if admission.ready else logging.WARNING,
                "New tickers: %d of %d left out while the refresher loads their history: %s",
                len(admission.warming), len(tickers), ", ".join(admission.warming))
    return admission


def _without_new_tickers(tickers) -> list:
    """v282: the same rule for the SHORT lane's repeat crawl of the base tickers."""
    return warming.without_new(tickers, watchlist=_watchlist_part(tickers),
                               open_tickers=_open_trade_tickers)
```

- [ ] **Step 4: Use them in `_sync_run_scan`**

Directly below `_size_frame_cache(tickers)`:

```python
    admission = _admit_tickers(tickers)   # v282: new tickers wait for the refresher's first load
    tickers = admission.ready
```

and in the `scan_stats` dict, below `"tickers": len(tickers),`, the line `"warming": list(admission.warming),`.

- [ ] **Step 5: Use them in `short_run._lane_inputs`**

Replace the line `base_frames = fetch._crawl_latest_data(list(base_tickers), None)` and its comment with:

```python
    # Cache-first: warm after the base scan. v282: without the tickers that scan left out.
    base_frames = fetch._crawl_latest_data(scan_run._without_new_tickers(base_tickers), None)
```

- [ ] **Step 6: Run the tests; they must pass**

```bash
for t in tests/scanning/test_new_tickers_scan.py tests/scanning/test_crawl_delta_path.py \
         tests/scanning/test_short_lane_scan.py tests/scanning/test_short_lane_split.py \
         tests/scanning/test_short_funnel.py tests/scanning/test_shock_step_gate.py \
         tests/scanning/test_kill_split.py tests/scanning/test_early_post_scan.py \
         tests/scanning/test_engine_v2_plans.py tests/scanning/test_stale_frame_guard.py \
         tests/scanning/test_outlook_run.py tests/marketdata/test_frame_cache_capacity.py \
         tests/scanning/test_same_decisions_live_path.py tests/infra/test_swallowed_ratchet.py; do
  python scripts/dev/testrun.py file "$t" || break
done
python scripts/dev/complexity_gate.py
```

Expected: 0 failed, 0 skipped; the gate prints `VERDICT: PASS` with `_sync_run_scan` still at 25.
`test_same_decisions_live_path.py` is V282-9's; leave it out if that task is not done yet. Any other red scan test is a
finding to report, not a test to edit.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/scanning/scan_run.py swingbot/core/scanning/short_run.py \
        tests/scanning/test_new_tickers_scan.py tests/scanning/test_crawl_delta_path.py
git -c user.email=caominhgiahuy@gmail.com commit --author="caominhgiahuy@gmail.com <caominhgiahuy@gmail.com>" -m "feat(v282): new tickers join the scan once their history is loaded"
```

### Task V282-14: Notice when every ticker is warming

**Model:** sonnet — one more check beside three like it, with a per-episode flag.

**Files:**
- Modify: `swingbot/commands/scanning/ops_watch.py` (one import; new code above `check_provider_health`)
- Modify: `swingbot/commands/scanning/loops.py` (`_session_scan_tick`, one line)
- Test: `tests/commands/test_all_warming_notice.py` (new; the `tests/commands/test_al*.py` glob already owns it)

**Interfaces:**
- Consumes: V282-13's row fields `tickers` and `warming`; existing `_latest_scan_row()`, `_post(embed)`,
  `notices.system_embed(kind, detail, description)`, `Kind.HEALTH_ALERT`.
- Produces: `ops_watch.check_all_warming(row: dict | None = None) -> bool`, True when it posted.

Decisions:
- The episode starts with a scan that had 0 tickers and a non-empty `warming`, and ends with any other scan row. It
  sends one message; there is no recovery message, because the next alerts and the scan row show it.
- The flag lives in the process, not in the heartbeat store: after a bot restart a lasting episode is reported once
  more, which is right, because a restart also starts the 15 minutes again.
- The call goes **above** `check_missing_days`: `test_book_status_latch.py` pins that `post_book_status` follows
  `check_provider_health` directly.
- `test_presence_off_loop.py` and `test_silent_alerts_channel.py` replace the three older checks and not this one.
  They stay as they are: the new check then only reads the newest telemetry row and posts nothing.

- [ ] **Step 1: Write the failing tests**

Create `tests/commands/test_all_warming_notice.py`:

```python
"""v282: one ops notice when a scan had no ticker to scan because every one is new."""
import asyncio
import inspect

import pytest

from swingbot.commands.scanning import loops, ops_watch
from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.scanning import telemetry

WARMING = {"at": "2027-01-04T15:00:00+00:00", "duration_s": 3.0, "tickers": 0,
           "warming": ["AAA", "BBB", "CCC"]}
PARTLY = {**WARMING, "tickers": 1, "warming": ["AAA", "BBB"]}


class _Channel:
    def __init__(self):
        self.sent, self.fail = [], False

    async def send(self, content=None, **kw):
        if self.fail:
            raise RuntimeError("discord down")
        self.sent.append(kw["embed"])


@pytest.fixture
def channel(monkeypatch):
    fake = _Channel()
    monkeypatch.setattr(loops, "_ops_channel", lambda: fake)
    monkeypatch.setattr(ops_watch, "_all_warming_open", False)
    swallowed_mod.reset()
    return fake


def _check(row):
    return asyncio.run(ops_watch.check_all_warming(row))


def test_one_notice_per_episode(channel):
    assert [_check(WARMING), _check(WARMING)] == [True, False]
    [embed] = channel.sent
    assert "no ticker was scanned" in embed.title
    assert "loading their history: 3" in embed.description and WARMING["at"] in embed.description
    assert _check(PARTLY) is False                   # the first one joined: the episode is over
    assert _check(WARMING) is True and len(channel.sent) == 2


@pytest.mark.parametrize("row", [
    PARTLY,
    {**WARMING, "tickers": 115, "warming": []},
    {**WARMING, "warming": []},                      # an empty watchlist is not "warming"
    {"at": WARMING["at"], "duration_s": 60.0, "tickers": 100},   # a row from before v282
])
def test_any_other_scan_posts_nothing(channel, row):
    assert _check(row) is False and channel.sent == []


def test_the_newest_scan_row_is_read_when_none_is_given(channel, monkeypatch):
    monkeypatch.setattr(telemetry, "recent_scan_telemetry", lambda n: [WARMING][:n])
    assert _check(None) is True
    monkeypatch.setattr(telemetry, "recent_scan_telemetry", lambda n: [])
    assert _check(None) is False


def test_without_an_ops_channel_the_notice_stays_due(channel, monkeypatch):
    monkeypatch.setattr(loops, "_ops_channel", lambda: None)
    assert _check(WARMING) is False
    monkeypatch.setattr(loops, "_ops_channel", lambda: channel)
    assert _check(WARMING) is True


def test_a_failed_send_is_counted_and_tried_again(channel):
    channel.fail = True
    assert _check(WARMING) is False
    assert swallowed_mod.snapshot()["ops.all_warming"]["count"] == 1
    channel.fail = False
    assert _check(WARMING) is True


def test_the_scan_tick_checks_it_after_the_scan():
    source = inspect.getsource(loops._session_scan_tick)
    assert (source.index("_scan_and_send(") < source.index("await ops_watch.check_all_warming()")
            < source.index("await ops_watch.check_missing_days()"))
```

- [ ] **Step 2: Run them; they must fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_all_warming_notice.py`
Expected: errors on `_all_warming_open`, and the last test fails on the missing call.

- [ ] **Step 3: Add the check to `ops_watch.py`**

Import `Kind` with `from swingbot.core.presentation.kinds import Kind`, beside the other `swingbot.core` imports.
Directly above `async def check_provider_health(`:

```python
#: v282: the notice of the current all-warming episode is out. In this process
#: only: after a restart an episode that still lasts is reported once more.
_all_warming_open = False


def all_warming(row: dict | None) -> bool:
    """True for a scan that left every ticker out because its history was loading."""
    return bool(row) and row.get("tickers") == 0 and bool(row.get("warming"))


def _all_warming_embed(row: dict):
    return notices.system_embed(Kind.HEALTH_ALERT, "no ticker was scanned", (
        f"• New tickers still loading their history: {len(row['warming'])}\n"
        f"• Scan at: {row.get('at') or '—'}\n"
        "The refresher loads them one at a time, and each joins the next scan. Until the "
        "first one has loaded there are no new signals. If this lasts more than a few "
        "minutes, check the refresher."))


async def _all_warming_check(row: dict | None) -> bool:
    global _all_warming_open
    row = row if row is not None else await _latest_scan_row()
    if not all_warming(row):
        _all_warming_open = False
        return False
    if _all_warming_open or not await _post(_all_warming_embed(row)):
        return False
    _all_warming_open = True
    return True


async def check_all_warming(row: dict | None = None) -> bool:
    """v282: one notice when a scan had no ticker to scan because every one is new.
    True when it was posted. Never raises into the scan tick."""
    try:
        return await _all_warming_check(row)
    except Exception as exc:
        swallowed(log, "ops.all_warming", exc, "all-warming check failed",
                  level=logging.ERROR, exc_info=True)
        return False
```

- [ ] **Step 4: Call it after each session scan**

In `loops._session_scan_tick`, between the snapshot refresh and `check_missing_days`:

```python
    await asyncio.to_thread(_refresh_snapshot_safely)
    await ops_watch.check_all_warming()
    await ops_watch.check_missing_days()
```

- [ ] **Step 5: Run the tests; they must pass**

```bash
for t in tests/commands/test_all_warming_notice.py tests/scanning/test_ops_watch.py \
         tests/commands/test_book_status_latch.py tests/commands/test_presence_off_loop.py \
         tests/infra/test_silent_alerts_channel.py tests/infra/test_swallowed_ratchet.py; do
  python scripts/dev/testrun.py file "$t" || break
done
python scripts/dev/complexity_gate.py
```

Expected: 0 failed; the gate prints `VERDICT: PASS`.

- [ ] **Step 6: Commit**

```bash
git add swingbot/commands/scanning/ops_watch.py swingbot/commands/scanning/loops.py \
        tests/commands/test_all_warming_notice.py
git -c user.email=caominhgiahuy@gmail.com commit --author="caominhgiahuy@gmail.com <caominhgiahuy@gmail.com>" -m "feat(v282): ops notice when a scan had only new tickers"
```
