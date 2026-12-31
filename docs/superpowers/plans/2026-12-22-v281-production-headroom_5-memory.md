# v281 — Production headroom — Part 5: freed memory goes back

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-22-v281-production-headroom-design.md](../specs/2026-12-22-v281-production-headroom-design.md)
**Index:** [2026-12-22-v281-production-headroom_0-index.md](2026-12-22-v281-production-headroom_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope: the C library keeps the memory a scan or a view build has freed, so a process stays near its peak size. V281-14
adds a helper that hands it back and logs how much, behind the switch `HEAP_TRIM`. V281-15 calls it in the bot and the
refresher after their heavy work. V281-16 calls it in the admin on a timer. This is a measurement first: V281-19
removes the call again in every process that gets back under 50 MB.

Order: V281-14 first; then V281-15 and V281-16, whose files are disjoint, so both may run at once. None of the tests
these tasks own needs the database. V281-14's tests import `scripts/perf/headroom_report.py` (V281-9), so the branch
starts from a `main` that has phase 1. Line numbers are of `89dedfbcd`; V281-6 and V281-7 move `scan_run.py`, so find
each place by its text.

# Phase 2 — Memory

### Task V281-14: `HEAP_TRIM` and the trim helper

**Model:** sonnet — a native call through `ctypes` that must be harmless on every platform, and a log line another script parses.

**Files:**
- Modify: `swingbot/config.py:1392-1396,2147,2165`
- Modify: `.env.example` (after `ADMIN_PREBUILT_VIEWS=on`)
- Modify: `tests/conftest.py:164` (`_pin_dotenv_settings`)
- Create: `swingbot/core/infra/heap_trim.py`
- Create: `tests/test_config_v281_keys.py`, `tests/infra/test_heap_trim.py`

**Interfaces:**
- Consumes: `swallowed(log, tag, exc, msg, *args, level=...)`; `scripts/perf/headroom_report.py::trim_summary(lines, since, until)`
  with `lines` of `(datetime, scan_id, message)` (V281-9).
- Produces:
  - `config.HEAP_TRIM: str`, `"on"` or `"off"`, default `"on"`; a typo keeps `"on"`.
  - `heap_trim.trim(process: str) -> float | None`: the MB given back; `None` when off, unsupported or failed; never
    raises. V281-15 and V281-16 call it as `heap_trim.trim(...)` through the module, so tests can patch it.
  - One INFO line per trim, exactly
    `heap trim process=<name> before_mb=<f> after_mb=<f> returned_mb=<f> ms=<d>`. `returned_mb` may be negative.
    Process names: `bot`, `refresher`, `admin`.

**Rules:**
- A missing symbol is not a failure: no log line, no count. A trim that fails is counted each time through
  `swallowed` and logged as a warning once per process, then at DEBUG.
- `trim` reads `config.HEAP_TRIM` on every call. That is what makes the switch work without a restart.
- Do not import `swingbot.core.scanning` here for its `rss_mb`: it would load the scan package into the refresher. The
  small private reader also goes away together with this module at v276's close-out.
- `tests/conftest.py` pins the switch off, like the v271 switches: on Linux, every existing `run_scan` and snapshot
  worker test would otherwise trim the test process's real heap. The trim tests switch it on themselves.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_config_v281_keys.py`:

```python
"""v281 V281-14: the heap-trim switch."""
import pytest

from swingbot import config
from tests._contracts.config_key_default_cast_contract import ConfigKeyDefaultCastContract
from tests._contracts.config_key_env_example_contract import ConfigKeyEnvExampleContract
from tests._contracts.config_key_position_contract import ConfigKeyPositionContract


def _field():
    return next(f for f in config.FIELDS if f.attr == "HEAP_TRIM")


def test_heap_trim_is_a_hot_reloadable_on_off_switch():
    field = _field()
    assert (field.key, field.section, field.type, field.default) == ("HEAP_TRIM", "Admin UI", "select", "on")
    assert [value for value, _label in field.options] == ["on", "off"]
    assert field.hot_reloadable is True and field.sensitive is False
    assert "HEAP_TRIM" not in config.searchable_attrs()
    assert "v281" in field.help


@pytest.mark.parametrize("raw, expected", [("on", "on"), ("OFF", "off"), ("offf", "on"), ("", "on")])
def test_a_typo_lands_on_the_shipped_default(raw, expected):
    assert config._MODE_VALUES["HEAP_TRIM"] == ("on", "off")
    assert config._MODE_FALLBACK["HEAP_TRIM"] == "on"
    assert config._cast(_field(), raw) == expected


def test_the_test_session_never_trims_its_own_heap():
    # tests/conftest.py::_pin_dotenv_settings: run_scan and the snapshot worker trim after their work.
    assert config.HEAP_TRIM == "off"


class TestConfigKeyDefaultCastContract(ConfigKeyDefaultCastContract):
    @pytest.fixture
    def default_cast(self):
        return ("HEAP_TRIM", "on")


class TestConfigKeyEnvExampleContract(ConfigKeyEnvExampleContract):
    @pytest.fixture
    def env_line(self):
        return "HEAP_TRIM=on"


class TestConfigKeyPositionContract(ConfigKeyPositionContract):
    @pytest.fixture
    def position(self):
        return ("HEAP_TRIM", "ADMIN_PREBUILT_VIEWS")
```

Create `tests/infra/test_heap_trim.py`:

```python
"""v281 V281-14: freed heap goes back to the system, measured, and never raises."""
import ctypes
import logging
import re
import sys
from datetime import datetime, timedelta, timezone

import pytest

from scripts.perf import headroom_report
from swingbot import config
from swingbot.core.infra import heap_trim, swallowed

LINE = r"heap trim process=bot before_mb=600\.0 after_mb=480\.5 returned_mb=119\.5 ms=\d+"


@pytest.fixture
def trimmed(monkeypatch, caplog):
    """HEAP_TRIM on, a fake malloc_trim and two RSS readings; yields the pads it was called with."""
    pads, readings = [], iter([600.0, 480.5] * 5)
    monkeypatch.setattr(config, "HEAP_TRIM", "on")
    monkeypatch.setattr(heap_trim, "_malloc_trim", lambda pad: pads.append(pad) or 1)
    monkeypatch.setattr(heap_trim, "_rss_mb", lambda: next(readings))
    monkeypatch.setattr(heap_trim, "_failure_logged", False)
    caplog.set_level(logging.DEBUG, logger=heap_trim.log.name)
    return pads


def _messages(caplog):
    return [r.getMessage() for r in caplog.records if r.name == heap_trim.log.name]


def _failures():
    return swallowed.snapshot().get("infra.heap_trim", {}).get("count", 0)


def test_a_trim_returns_the_mb_and_logs_one_info_line(trimmed, caplog):
    assert heap_trim.trim("bot") == 119.5
    assert trimmed == [0]
    (record,) = [r for r in caplog.records if r.name == heap_trim.log.name]
    assert record.levelno == logging.INFO
    assert re.fullmatch(LINE, record.getMessage())


@pytest.mark.parametrize("process, after, returned", [
    ("bot", 480.5, 119.5), ("refresher", 600.0, 0.0), ("admin", 601.5, -1.5)])
def test_the_headroom_report_reads_the_line(trimmed, monkeypatch, caplog, process, after, returned):
    readings = iter([600.0, after])
    monkeypatch.setattr(heap_trim, "_rss_mb", lambda: next(readings))
    assert heap_trim.trim(process) == returned
    at = datetime(2026, 1, 5, 15, 0, tzinfo=timezone.utc)
    lines = [(at, "-", message) for message in _messages(caplog)]
    got = headroom_report.trim_summary(lines, at, at + timedelta(hours=1))
    assert list(got) == [process]
    assert (got[process]["n"], got[process]["returned_mb_median"]) == (1, returned)


def test_the_switch_off_is_a_silent_no_op(trimmed, monkeypatch, caplog):
    monkeypatch.setattr(config, "HEAP_TRIM", "off")
    assert heap_trim.trim("bot") is None
    assert trimmed == [] and _messages(caplog) == []


def test_a_missing_symbol_is_a_silent_no_op(trimmed, monkeypatch, caplog):
    monkeypatch.setattr(heap_trim, "_malloc_trim", None)
    before = _failures()
    assert heap_trim.trim("bot") is None
    assert _messages(caplog) == [] and _failures() == before


def test_a_raising_call_is_counted_each_time_and_warned_once(trimmed, monkeypatch, caplog):
    def boom(_pad):
        raise OSError("no heap")
    monkeypatch.setattr(heap_trim, "_malloc_trim", boom)
    before = _failures()
    assert [heap_trim.trim("bot"), heap_trim.trim("bot")] == [None, None]
    assert _failures() == before + 2
    assert [r.levelno for r in caplog.records if r.name == heap_trim.log.name] == [logging.WARNING, logging.DEBUG]


def test_an_unreadable_memory_reading_does_not_trim_or_raise(trimmed, monkeypatch):
    def unreadable():
        raise FileNotFoundError("/proc/self/status")
    monkeypatch.setattr(heap_trim, "_rss_mb", unreadable)
    assert heap_trim.trim("bot") is None
    assert trimmed == []


@pytest.mark.parametrize("error", [AttributeError("musl"), OSError("no libc"), TypeError("Windows")])
def test_a_platform_without_malloc_trim_loads_none(monkeypatch, error):
    def library(_name):
        raise error
    monkeypatch.setattr(ctypes, "CDLL", library)
    assert heap_trim._load_malloc_trim() is None


def test_rss_reads_the_vmrss_line(tmp_path):
    status = tmp_path / "status"
    status.write_text("Name:\tpython\nVmPeak:\t  999999 kB\nVmRSS:\t  409600 kB\n", encoding="ascii")
    assert heap_trim._rss_mb(str(status)) == 400.0


@pytest.mark.skipif(heap_trim._malloc_trim is None, reason="malloc_trim is glibc-only")
def test_the_real_call_works_on_glibc(monkeypatch):
    monkeypatch.setattr(config, "HEAP_TRIM", "on")
    assert isinstance(heap_trim.trim("bot"), float)


@pytest.mark.skipif(sys.platform != "win32", reason="the Windows no-op")
def test_windows_has_no_malloc_trim():
    assert heap_trim._malloc_trim is None
```

- [ ] **Step 2: Run them to see them fail**

```bash
python scripts/dev/testrun.py file tests/test_config_v281_keys.py
python scripts/dev/testrun.py file tests/infra/test_heap_trim.py
```

Expected: the first file fails (`StopIteration`, and no attribute `HEAP_TRIM` on the config module). The second fails
at collection with `cannot import name 'heap_trim' from 'swingbot.core.infra'`. If it names `headroom_report` instead,
the branch lacks V281-9: stop and tell the controller.

- [ ] **Step 3: Add the switch**

In `swingbot/config.py`, directly after the `ADMIN_PREBUILT_VIEWS` field (the last one of the "Admin UI" section):

```python
    Field("HEAP_TRIM", "HEAP_TRIM", "Admin UI", "Return freed memory to the system",
          type="select", default="on", options=["on", "off"],
          help="v281. 'on' = the bot after each scan, the refresher after each snapshot batch and "
               "the admin every ten minutes hand freed heap memory back to the system and log how "
               "much ('heap trim' lines). 'off' = never. Linux containers only; it changes no scan "
               "result. Read at each trim: no restart."),
```

In `_MODE_VALUES`, after the `ADMIN_PREBUILT_VIEWS` line:

```python
    "HEAP_TRIM": ("on", "off"),
```

In `_MODE_FALLBACK`, extend the line that holds the two admin switches:

```python
                  "ADMIN_STORE_SNAPSHOT": "on", "ADMIN_PREBUILT_VIEWS": "on", "HEAP_TRIM": "on",
```

In `.env.example`, directly after `ADMIN_PREBUILT_VIEWS=on`:

```text
# v281: 'off' stops the bot, the refresher and the admin from handing freed heap memory back
# to the system after their heavy work (rollback switch; it changes no scan result).
HEAP_TRIM=on
```

In `tests/conftest.py`, in `_pin_dotenv_settings`, after the line that sets `FRESHNESS_BY_DATE` to `"off"`:

```python
    # v281: every run_scan and every started snapshot worker would trim the test
    # process's real heap on Linux. Off for every test; the trim tests switch it on.
    monkeypatch.setattr(config, "HEAP_TRIM", "off")
```

- [ ] **Step 4: Write the helper**

Create `swingbot/core/infra/heap_trim.py`:

```python
"""Hand freed heap pages back to the system after heavy work (v281).

glibc keeps the pages a scan or a view build freed, so a process's resident
memory stays near its peak. ``malloc_trim(0)`` returns them. The bot trims after
each scan (``scan_run.run_scan``), the refresher after each snapshot batch
(``SnapshotWorker._loop``), the admin every ten minutes (``admin/heap_trim_job``).

This is a measurement first: each trim logs one line, read by
``scripts/perf/headroom_report.py``. A process that gets back under 50 MB loses
its call. ``HEAP_TRIM`` goes, with this module, at v276's close-out.

``malloc_trim`` exists in glibc only: on Windows, macOS and musl ``trim`` does
nothing and logs nothing. The call releases the GIL but holds glibc's heap lock,
so run it off the event loop. ``trim`` never raises.
"""
from __future__ import annotations

import ctypes
import logging
import time

from swingbot import config
from swingbot.core.infra.swallowed import swallowed

log = logging.getLogger(__name__)

_failure_logged = False


def _load_malloc_trim():
    """glibc's ``malloc_trim``, or None where the C library has none."""
    try:
        function = ctypes.CDLL(None).malloc_trim
    except (AttributeError, OSError, TypeError):  # musl and macOS; no library; Windows
        return None
    function.argtypes = [ctypes.c_size_t]
    function.restype = ctypes.c_int
    return function


_malloc_trim = _load_malloc_trim()


def _rss_mb(status_path: str = "/proc/self/status") -> float:
    """This process's resident memory in MB. Raises when it cannot be read.

    ``scanning/structure.rss_mb`` reads the same line, but importing the scan
    package here would load it into the refresher, which this module must shrink.
    """
    with open(status_path, encoding="ascii", errors="replace") as handle:
        line = next(row for row in handle if row.startswith("VmRSS:"))
    return int(line.split()[1]) / 1024


def _measured_trim(process: str) -> float:
    before = _rss_mb()
    started = time.perf_counter()
    _malloc_trim(0)
    ms = int((time.perf_counter() - started) * 1000)
    after = _rss_mb()
    returned = round(before - after, 1)
    # Parsed by scripts/perf/headroom_report.py::_TRIM: keep the two in step.
    log.info("heap trim process=%s before_mb=%.1f after_mb=%.1f returned_mb=%.1f ms=%d",
             process, before, after, returned, ms)
    return returned


def trim(process: str) -> float | None:
    """Return freed memory to the system; the MB the process gave back.

    `process` is ``bot``, ``refresher`` or ``admin``. None when ``HEAP_TRIM`` is
    off, the platform has no ``malloc_trim``, or the trim failed: a failure is
    counted every time and logged as a warning once per process.
    """
    global _failure_logged
    if config.HEAP_TRIM != "on" or _malloc_trim is None:
        return None
    try:
        return _measured_trim(process)
    except Exception as exc:  # noqa: BLE001 - housekeeping never reaches its caller
        level = logging.DEBUG if _failure_logged else logging.WARNING
        _failure_logged = True
        swallowed(log, "infra.heap_trim", exc, "heap trim failed in %s: %s", process, exc, level=level)
        return None
```

- [ ] **Step 5: Run the tests to see them pass**

```bash
python scripts/dev/testrun.py file tests/test_config_v281_keys.py
python scripts/dev/testrun.py file tests/infra/test_heap_trim.py
python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py
python scripts/dev/testrun.py file tests/infra/test_scan_params_coverage.py
python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py
python scripts/dev/testrun.py file tests/admin/test_api_v1_system_settings.py
python scripts/dev/complexity_gate.py
```

Expected: `0 failed`. On Windows `test_the_real_call_works_on_glibc` is skipped (CI runs it on Linux), and on Linux
`test_windows_has_no_malloc_trim` is. Nothing else may be skipped in the two new files.

- [ ] **Step 6: Commit**

```bash
git add swingbot/config.py .env.example tests/conftest.py tests/test_config_v281_keys.py
git commit -m "feat(v281): HEAP_TRIM switch, on by default"
git add swingbot/core/infra/heap_trim.py tests/infra/test_heap_trim.py
git commit -m "feat(v281): heap trim helper returns freed memory and logs how much"
```

The author and committer must be `caominhgiahuy@gmail.com`. Each message is the subject line only.

### Task V281-15: The bot and the refresher trim after their heavy work

**Model:** sonnet — two small call sites, one of them a background task that must not delay an alert.

**Files:**
- Modify: `swingbot/core/scanning/scan_run.py:25,2406-2443` (import; new `_start_heap_trim` above `run_scan`; `run_scan`)
- Modify: `swingbot/refresher/snapshot_job.py:24,254-271` (import; `SnapshotWorker._loop`)
- Create: `tests/scanning/test_run_scan_trim.py`
- Modify: `tests/admin_snapshots/test_snapshot_worker.py:20` (import) and its end (three tests)

**Interfaces:**
- Consumes: `heap_trim.trim(process: str) -> float | None` (V281-14); it never raises.
- Produces: `scan_run._heap_trim_task: asyncio.Task | None` and `scan_run._start_heap_trim() -> None`, both private.
  `run_scan` keeps its signature and result.

**Rules (index, Handoff 2 and 7):**
- `run_scan` never awaits the trim. The caller posts the alerts after it returns, and no alert may wait for this.
- The task is held in a module-level name until it ends; asyncio itself holds only a weak reference. A trim still
  running makes the next one skip.
- It starts once the result is ready, after the close and near-close notices, and inside `scan_context`, so that the
  log line carries the scan id. A scan that raises starts none.
- `run_short_universe_scan` does not pass through `run_scan` and gets no trim. The docstring below says so.
- In the refresher the call belongs in `_loop`, on the worker thread. Not in `submit`, which only queues, and not in
  `run_batch`, which tests and callers run directly. It also runs after a batch that raised.
- Always call `heap_trim.trim(...)` through the module. Do not touch `_sync_run_scan` (complexity 25).

- [ ] **Step 1: Write the failing tests**

Create `tests/scanning/test_run_scan_trim.py`:

```python
"""v281 V281-15: run_scan starts a heap trim in the background and never waits for it."""
import asyncio
import threading

import pytest

from swingbot import config
from swingbot.core.infra.logsetup import scan_id_var
from swingbot.core.scanning import runstate, scan_run


class Trim:
    """heap_trim.trim: records its calls; ``gate`` cleared blocks it until set."""

    def __init__(self):
        self.calls, self.threads, self.scan_ids = [], [], []
        self.entered, self.gate = threading.Event(), threading.Event()
        self.gate.set()

    def __call__(self, process):
        self.threads.append(threading.get_ident())
        self.scan_ids.append(scan_id_var.get())
        self.entered.set()
        self.gate.wait(10)
        self.calls.append(process)


@pytest.fixture
def trim(tmp_path, monkeypatch):
    # Same isolation as tests/scanning/test_run_scan_scan_id.py.
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(runstate, "_mark_running", lambda running: None)
    monkeypatch.setattr(runstate, "_clear_stop", lambda: None)
    monkeypatch.setattr(scan_run, "_sync_run_scan", lambda *a, **kw: (["alert"], [], []))
    monkeypatch.setattr(scan_run, "_heap_trim_task", None)
    fake = Trim()
    monkeypatch.setattr(scan_run.heap_trim, "trim", fake)
    return fake


def test_run_scan_returns_while_the_trim_is_still_blocked(trim):
    trim.gate.clear()

    async def main():
        try:
            assert await asyncio.wait_for(scan_run.run_scan(), 5) == ["alert"]
            assert await asyncio.to_thread(trim.entered.wait, 5)
            assert trim.calls == [] and not scan_run._heap_trim_task.done()
        finally:
            trim.gate.set()
        await scan_run._heap_trim_task

    asyncio.run(main())
    assert trim.calls == ["bot"]


def test_a_running_trim_makes_the_next_one_skip(trim):
    trim.gate.clear()

    async def main():
        try:
            await asyncio.wait_for(scan_run.run_scan(), 5)
            running = scan_run._heap_trim_task
            assert await asyncio.wait_for(scan_run.run_scan(), 5) == ["alert"]
            assert scan_run._heap_trim_task is running
        finally:
            trim.gate.set()
        await running
        await scan_run.run_scan()                       # the first one ended: this scan trims again
        await scan_run._heap_trim_task

    asyncio.run(main())
    assert trim.calls == ["bot", "bot"]


def test_the_trim_runs_off_the_event_loop_under_the_scan_id(trim):
    async def main():
        await scan_run.run_scan()
        await scan_run._heap_trim_task

    asyncio.run(main())
    assert trim.threads != [threading.get_ident()] and len(trim.threads) == 1
    assert trim.scan_ids[0].startswith("s-") and scan_id_var.get() == "-"


def test_the_trim_starts_after_the_close_notices(trim, monkeypatch):
    seen = []

    async def notify(_bot, closed):
        seen.append((closed, scan_run._heap_trim_task))

    monkeypatch.setattr(scan_run, "_sync_run_scan", lambda *a, **kw: ([], ["closed"], []))
    monkeypatch.setattr(scan_run, "notify_closed_trades", notify)

    async def main():
        await scan_run.run_scan(bot=object())
        await scan_run._heap_trim_task

    asyncio.run(main())
    assert seen == [(["closed"], None)] and trim.calls == ["bot"]


def test_a_scan_that_raises_starts_no_trim(trim, monkeypatch):
    def boom(*_args, **_kwargs):
        raise RuntimeError("fetch died")

    monkeypatch.setattr(scan_run, "_sync_run_scan", boom)
    with pytest.raises(RuntimeError):
        asyncio.run(scan_run.run_scan())
    assert scan_run._heap_trim_task is None and trim.calls == []
```

In `tests/admin_snapshots/test_snapshot_worker.py`, add one import above the `SnapshotWorker` import:

```python
from swingbot.refresher import snapshot_job
from swingbot.refresher.snapshot_job import SnapshotWorker
```

and append at the end of the file:

```python
@pytest.fixture
def trims(monkeypatch):
    """v281: every heap trim, as (process, thread name)."""
    calls = []
    monkeypatch.setattr(snapshot_job.heap_trim, "trim",
                        lambda process: calls.append((process, threading.current_thread().name)))
    return calls


def test_the_worker_trims_once_after_each_batch_on_its_own_thread(trims):
    env = make()
    at_build = []

    def build():
        at_build.append(len(trims))
        return result({"heat": 1})
    env.builders["risk"] = build
    env.w.start()                                       # its first wake finds nothing: no trim
    try:
        assert env.w.submit(["risk"]) == ["risk"]
        assert wait_until(lambda: trims)
        env.rows.rows.clear()
        assert env.w.submit(["risk"]) == ["risk"]
        assert wait_until(lambda: len(trims) == 2)
    finally:
        env.w.stop()
    assert at_build == [0, 1]                           # always after the batch, never before
    assert trims == [("refresher", "snapshot-worker")] * 2


def test_a_raising_batch_is_trimmed_too(trims):
    env = make()

    def broken_builders():
        raise RuntimeError("builders boom")
    env.w._builders_fn = broken_builders
    env.w.start()
    try:
        assert env.w.submit(["risk"]) == ["risk"]
        assert wait_until(lambda: trims)
        assert _worker_alive()
    finally:
        env.w.stop()
    assert trims == [("refresher", "snapshot-worker")]


def test_submit_and_a_direct_run_batch_never_trim(trims):
    env = make()
    env.builders["risk"] = lambda: result({"heat": 1})
    assert env.w.submit(["risk"]) == ["risk"]
    assert env.w.run_batch(["risk"]) == ["risk"]
    assert trims == []
```

- [ ] **Step 2: Run them to see them fail**

```bash
python scripts/dev/testrun.py file tests/scanning/test_run_scan_trim.py
python scripts/dev/testrun.py file tests/admin_snapshots/test_snapshot_worker.py
```

Expected: all five tests of the first file stop in the `trim` fixture (`scan_run` has no attribute
`_heap_trim_task`). In the second file only the three new tests stop, in the `trims` fixture (`snapshot_job` has no
attribute `heap_trim`).

- [ ] **Step 3: Start the trim in `run_scan`**

In `swingbot/core/scanning/scan_run.py`, change the import:

```python
from swingbot.core.infra import events, heap_trim
```

Directly above `async def run_scan(`, add:

```python
# v281: the heap trim in flight, or the last one that ended. asyncio holds only a
# weak reference to a task; this one keeps a running trim alive.
_heap_trim_task: "asyncio.Task | None" = None


def _start_heap_trim() -> None:
    """Return the scan's freed memory in the background, one trim at a time (v281).

    Never awaited: the caller posts the alerts next. A trim still running makes
    this one skip. The SHORT extra lane (``run_short_universe_scan``) does not
    pass through ``run_scan`` and has no trim of its own; the next scan's trim
    returns whatever it left.
    """
    global _heap_trim_task
    if _heap_trim_task is not None and not _heap_trim_task.done():
        return
    _heap_trim_task = asyncio.create_task(asyncio.to_thread(heap_trim.trim, "bot"))
```

At the end of `run_scan`, replace the `with scan_context(...)` block; the arguments stay as they are:

```python
    with scan_context(new_scan_id()):
        alerts = await _run_scan_in_context(horizon_filter, require_confirmation, bot,
                                            progress, min_confluence, step_shock=step_shock,
                                            early_post_wake=early_post_wake)
        _start_heap_trim()  # inside the scan id, so its log line carries it
        return alerts
```

- [ ] **Step 4: Trim in the refresher's worker loop**

In `swingbot/refresher/snapshot_job.py`, above the `swallowed` import, add:

```python
from swingbot.core.infra import heap_trim
```

At the end of `SnapshotWorker._loop`, inside the `while` and after the whole `try`/`except`, add the last two lines:

```python
            try:
                self.run_batch(batch)
            except Exception as exc:  # noqa: BLE001 - the worker thread never dies
                swallowed(log, "ops.refresher.snapshot.worker", exc)
                with self._lock:  # never leave a key stuck as active
                    self._active.difference_update(batch)
            # v281: here, not after submit, which only queues. A failed batch leaves garbage too.
            heap_trim.trim("refresher")
```

- [ ] **Step 5: Run the tests to see them pass**

```bash
python scripts/dev/testrun.py file tests/scanning/test_run_scan_trim.py
python scripts/dev/testrun.py file tests/scanning/test_run_scan_scan_id.py
python scripts/dev/testrun.py file tests/scanning/test_run_scan_publishes_progress.py
python scripts/dev/testrun.py file tests/admin_snapshots/test_snapshot_worker.py
python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py
python scripts/dev/complexity_gate.py
```

Expected: `0 failed`, no skips in the two files this task owns, the two existing `run_scan` files unedited, and the
gate reports nothing new. `test_a_steady_build_lands_with_its_fingerprint_and_a_replay_is_rejected` (existing) has a
2 s build budget and can miss it on a cold first run; run the file once more before looking for a cause.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning/scan_run.py tests/scanning/test_run_scan_trim.py
git commit -m "feat(v281): the bot trims its heap in the background after each scan"
git add swingbot/refresher/snapshot_job.py tests/admin_snapshots/test_snapshot_worker.py
git commit -m "feat(v281): the refresher trims its heap after each snapshot batch"
```

The author and committer must be `caominhgiahuy@gmail.com`. Each message is the subject line only.

### Task V281-16: The admin trims every ten minutes

**Model:** sonnet — one more daemon thread in the gunicorn worker: started once, never under tests.

**Files:**
- Create: `swingbot/admin/heap_trim_job.py`
- Modify: `swingbot/admin/app.py:54,304-306` (import; one `install` call)
- Create: `tests/admin/test_heap_trim_job.py`

**Interfaces:**
- Consumes: `heap_trim.trim(process: str) -> float | None` (V281-14); it never raises.
- Produces: `heap_trim_job.install(app) -> None`, `ensure_started() -> None`, `stop() -> None`, `INTERVAL_S = 600`.

**Rules:**
- One thread per process, started by the first request with `current_app.testing` false. `gunicorn` runs one worker
  with `preload_app = False`, so the thread must not start at import: it would live in the wrong process.
- The first trim comes one full interval after the start, never inside a request.
- The thread starts even while `HEAP_TRIM` is `off`: `trim` reads the switch at each turn, so a saved `.env` works in
  both directions without a restart.
- A thread that cannot start is counted (`ops.admin.heap_trim_job`) and retried on the next request. No request fails.
- `app.py` is also being edited by v272: add the two places below and nothing else.

- [ ] **Step 1: Write the failing tests**

Create `tests/admin/test_heap_trim_job.py`:

```python
"""v281 V281-16: the admin trims its heap from one daemon thread, on a timer."""
import threading
import time

import pytest
from flask import Flask

from swingbot.admin import heap_trim_job as job


@pytest.fixture(autouse=True)
def _clean():
    job.stop()
    yield
    job.stop()


@pytest.fixture
def trims(monkeypatch):
    """Every trim, as (process, thread name)."""
    calls = []
    monkeypatch.setattr(job.heap_trim, "trim",
                        lambda process: calls.append((process, threading.current_thread().name)))
    return calls


def _threads():
    return [t for t in threading.enumerate() if t.name == "admin-heap-trim" and t.is_alive()]


def _wait_for(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def test_it_trims_the_admin_again_and_again_until_stopped(trims, monkeypatch):
    monkeypatch.setattr(job, "INTERVAL_S", 0.01)
    job.ensure_started()
    assert _wait_for(lambda: len(trims) >= 2)
    job.stop()
    assert _threads() == []
    assert set(trims) == {("admin", "admin-heap-trim")}


def test_the_first_trim_waits_a_full_interval(trims):
    assert job.INTERVAL_S == 600
    job.ensure_started()
    time.sleep(0.05)
    (thread,) = _threads()
    assert thread.daemon and trims == []


def test_concurrent_first_requests_start_one_thread(trims):
    gate = threading.Barrier(8)

    def request():
        gate.wait()
        job.ensure_started()

    requests = [threading.Thread(target=request) for _ in range(8)]
    for thread in requests:
        thread.start()
    for thread in requests:
        thread.join()
    assert len(_threads()) == 1


def test_stop_then_start_gives_a_new_thread(trims):
    job.ensure_started()
    (first,) = _threads()
    job.stop()
    job.ensure_started()
    (second,) = _threads()
    assert second is not first


def test_a_failing_start_is_swallowed_and_retried(trims, monkeypatch):
    class NoThread(threading.Thread):
        def start(self):
            raise RuntimeError("can't start new thread")

    with monkeypatch.context() as patched:
        patched.setattr(job.threading, "Thread", NoThread)
        job.ensure_started()
    assert job._thread is None
    job.ensure_started()
    assert len(_threads()) == 1


@pytest.mark.parametrize("testing, expected", [(False, 1), (True, 0)])
def test_install_starts_it_on_a_real_request_only(trims, testing, expected):
    app = Flask(__name__)
    app.testing = testing
    app.add_url_rule("/x", "x", lambda: "ok")
    job.install(app)
    assert _threads() == []                             # installing starts nothing
    client = app.test_client()
    assert client.get("/x").status_code == client.get("/x").status_code == 200
    assert len(_threads()) == expected


def test_the_admin_app_installs_it(admin_app):
    assert job._start_on_first_request in admin_app.before_request_funcs[None]
```

- [ ] **Step 2: Run them to see them fail**

Run: `python scripts/dev/testrun.py file tests/admin/test_heap_trim_job.py`
Expected: a collection error, `cannot import name 'heap_trim_job' from 'swingbot.admin'`.

- [ ] **Step 3: Write the job**

Create `swingbot/admin/heap_trim_job.py`:

```python
"""The admin's heap trim: one daemon thread, every ten minutes (v281).

The admin has no scan or batch to trim after, so it trims on a timer. The thread
starts on the first non-testing request, the way ``events/snapshot_listener``
does: gunicorn runs ``preload_app = False`` with one worker, so it lives in that
worker. It starts whatever ``HEAP_TRIM`` says, because ``heap_trim.trim`` reads
the switch at every trim: a saved .env turns trimming on or off without a restart.
"""
from __future__ import annotations

import logging
import threading

from flask import Flask, current_app

from swingbot.core.infra import heap_trim
from swingbot.core.infra.swallowed import swallowed

log = logging.getLogger(__name__)

INTERVAL_S = 600

_lock = threading.Lock()
_thread: threading.Thread | None = None
_stop = threading.Event()


def _loop(stop_event: threading.Event) -> None:
    while not stop_event.wait(INTERVAL_S):
        heap_trim.trim("admin")


def ensure_started() -> None:
    """Start the process's trim thread once; a failed start is retried on the next request."""
    global _thread, _stop
    with _lock:
        if _thread is not None:
            return
        stop_event = threading.Event()
        thread = threading.Thread(target=_loop, args=(stop_event,), name="admin-heap-trim", daemon=True)
        try:
            thread.start()
        except Exception as exc:  # noqa: BLE001 - housekeeping never fails a request
            swallowed(log, "ops.admin.heap_trim_job", exc)
            return
        _thread, _stop = thread, stop_event


def stop() -> None:
    """Stop and forget the thread (tests, shutdown)."""
    global _thread
    with _lock:
        thread, _thread = _thread, None
        _stop.set()
    if thread is not None:
        thread.join(5.0)


def _start_on_first_request() -> None:
    if _thread is not None or current_app.testing:
        return
    ensure_started()


def install(app: Flask) -> None:
    """Start the thread from ``app``'s first real request. Called once by app.py."""
    app.before_request(_start_on_first_request)
```

- [ ] **Step 4: Install it in the app**

In `swingbot/admin/app.py`, below `from . import freshness`:

```python
from . import heap_trim_job
```

and directly after `snapshot_listener.install(app)`:

```python
# v281: hand freed heap memory back to the system every ten minutes, from a daemon
# thread started on the first non-testing request.
heap_trim_job.install(app)
```

- [ ] **Step 5: Run the tests to see them pass**

```bash
python scripts/dev/testrun.py file tests/admin/test_heap_trim_job.py
python scripts/dev/testrun.py file tests/admin/test_snapshot_listener.py
python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py
python scripts/dev/complexity_gate.py
```

Expected: `0 failed`, no skips in the new file, `test_snapshot_listener.py` unedited, and the gate reports nothing new.

- [ ] **Step 6: Commit**

```bash
git add swingbot/admin/heap_trim_job.py swingbot/admin/app.py tests/admin/test_heap_trim_job.py
git commit -m "feat(v281): the admin trims its heap every ten minutes"
```

The author and committer must be `caominhgiahuy@gmail.com`. The message is the subject line only.
