# v273 part 3b — Chart worker proof: the real spawned process

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-15-v273-simple-first-alerts-design.md](../specs/2026-12-15-v273-simple-first-alerts-design.md)
**Index:** [2026-12-15-v273-simple-first-alerts_0-index.md](2026-12-15-v273-simple-first-alerts_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff decisions apply.

Split from part 3 (`2026-12-15-v273-simple-first-alerts_3-chart-worker.md`) only for the 1500-line file cap; V273-11 needs V273-9 and V273-9b from that file.

---

# Phase 3 — Chart worker (continued)

### Task V273-11: Chart worker parity and process tests (slow)

**Model:** sonnet — tests only, against a real spawned process; no production code changes.

**Files:**
- Test: `tests/charts/test_chart_worker_parity.py` (new; `tests/charts/` is already a suite, every test here is `pytest.mark.slow` through `pytestmark`)

**Interfaces:**
- Consumes: V273-8 `ChartJob`, `run_inline`; V273-9 `render`, `_pool`, `_failures`; V273-9b `begin_scan`, `shutdown`, `_font_state` (monkeypatched to pin the font that crosses to the child); existing `generate_trade_chart`, `render_decision_chart`, `tests.conftest.make_trend_df`, `tests.charts.test_decision_chart.FakePlan`.
- Produces: nothing consumed later.

**What this proves (spec, Testing: chart worker).** The fake pools of V273-9 and V273-9b cover the control flow. This file runs the real spawn-context process and checks five things. Both chart functions draw the same pixels in the worker as in-thread, with the Inter slot absent (the repo's state) and present (a real TTF passed through the initializer). The worker receives a tz-aware frame with the same last bar. A timeout kills the real process. A crash falls back in-thread. Shutdown leaves no child alive. Pixels are compared as decoded arrays (`matplotlib.image.imread`), never file bytes, so PNG metadata cannot make the test flaky. The `CHART_RENDER_TIMEOUT_S` used for the parity renders is generous (60 s): a cold spawn plus the chart imports takes several seconds on Windows.

- [ ] **Step 1: Write the tests**

Create `tests/charts/test_chart_worker_parity.py`:

```python
"""V273-11: the real spawned chart worker -- pixel parity, frame identity, kill, crash, shutdown."""
import multiprocessing
import os
import shutil
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")

import matplotlib.image as mpimg
import numpy as np
import pytest
from matplotlib import font_manager

import swingbot.config as config
from swingbot.core.charts.decision_chart import render_decision_chart
from swingbot.core.charts.trade_chart import generate_trade_chart
from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.scanning import chart_worker
from swingbot.core.scanning.chart_worker import ChartJob
from tests.charts.test_decision_chart import FakePlan
from tests.conftest import make_trend_df

pytestmark = pytest.mark.slow


def _in_child():
    return multiprocessing.parent_process() is not None


def _draw(path):
    return path


def _frame_identity(df):
    return f"{df.index.tz}|{df.index[-1].isoformat()}|{len(df)}"


def _sleep_in_child(path):
    if _in_child():
        time.sleep(60)
    return path


def _exit_in_child(path):
    if _in_child():
        os._exit(1)
    return path


def _count(tag):
    return swallowed_mod.snapshot().get(tag, {}).get("count", 0)


@pytest.fixture
def frame():
    return make_trend_df(300, +0.15).tz_localize("America/New_York")


@pytest.fixture(autouse=True)
def worker(monkeypatch):
    for name, value in {"_pool": None, "_generation": 0, "_tail": None, "_failures": 0}.items():
        monkeypatch.setattr(chart_worker, name, value)
    for name, value in {"CHART_RENDER_PROCESS": "on", "CHART_RENDER_TIMEOUT_S": 60,
                        "ALERT_FULL_HOLD_S": 180}.items():
        monkeypatch.setattr(config, name, value)
    yield
    chart_worker.shutdown(kill=True)


def _legacy_job(df, out_dir):
    close = float(df["Close"].iloc[-1])
    return ChartJob(generate_trade_chart,
                    ("AAPL", df, close * 0.99, close * 0.95, close * 1.08, "bullish",
                     "Support/Resistance", "4 weeks", str(out_dir)),
                    {"filename": "AAPL_t1.png", "currency_symbol": "$", "target2": close * 1.12,
                     "target_sources": ["r1"], "stop_sources": ["swing"], "horizon": {},
                     "market_price": close},
                    "AAPL", "AAPL_t1.png")


def _decision_job(df, out_dir):
    return ChartJob(render_decision_chart, ("AAPL", df, FakePlan(), {}, str(out_dir)), {},
                    "AAPL", "AAPL_t1.png")


def _worker_render(job):
    before = sum(_count(tag) for tag in ("scan.chart_worker.result", "scan.chart_worker.timeout",
                                         "scan.chart_worker.pickle", "scan.chart_worker.submit"))
    out = chart_worker.render(job)
    after = sum(_count(tag) for tag in ("scan.chart_worker.result", "scan.chart_worker.timeout",
                                        "scan.chart_worker.pickle", "scan.chart_worker.submit"))
    assert after == before and chart_worker._failures == 0, "rendered by the fallback, not the worker"
    return out


def _same_pixels(a, b):
    return np.array_equal(mpimg.imread(a), mpimg.imread(b))


@pytest.mark.parametrize("make_job", [_legacy_job, _decision_job], ids=["legacy", "decision"])
def test_the_worker_draws_the_same_pixels_as_the_thread(tmp_path, frame, make_job):
    inline = chart_worker.run_inline(make_job(frame, tmp_path / "inline"))
    worked = _worker_render(make_job(frame, tmp_path / "worker"))
    assert worked.chart_filename == inline.chart_filename
    assert Path(worked.chart_path).parent == tmp_path / "worker"
    assert _same_pixels(inline.chart_path, worked.chart_path)
    assert worked.stages["render_pickle_s"] is not None and worked.stages["render_s"] is not None


def test_a_font_passed_through_the_initializer_draws_the_same_pixels(tmp_path, frame, monkeypatch):
    ttf = tmp_path / "Inter-Medium.ttf"
    shutil.copy(Path(matplotlib.get_data_path()) / "fonts" / "ttf" / "DejaVuSerif.ttf", ttf)
    default = chart_worker.run_inline(_legacy_job(frame, tmp_path / "default"))
    font_manager.fontManager.addfont(str(ttf))
    monkeypatch.setitem(matplotlib.rcParams, "font.family", ["DejaVu Serif"])
    monkeypatch.setattr(chart_worker, "_font_state", lambda: (str(ttf), ["DejaVu Serif"]))
    inline = chart_worker.run_inline(_legacy_job(frame, tmp_path / "inline"))
    worked = _worker_render(_legacy_job(frame, tmp_path / "worker"))
    assert _same_pixels(inline.chart_path, worked.chart_path)
    assert not _same_pixels(default.chart_path, worked.chart_path)   # the font really crossed


def test_the_worker_gets_the_tz_aware_frame_with_the_same_last_bar(frame):
    job = ChartJob(_frame_identity, (frame,), {}, "AAPL", None)
    assert _worker_render(job).chart_path == _frame_identity(frame)
    assert "America/New_York" in _frame_identity(frame)


def test_a_timeout_kills_the_real_process_and_renders_in_thread(tmp_path, monkeypatch):
    _worker_render(ChartJob(_draw, (str(tmp_path / "warm.png"),), {}, "AAPL", None))   # pool up
    procs = list(chart_worker._pool._processes.values())
    monkeypatch.setattr(config, "CHART_RENDER_TIMEOUT_S", 2)
    out = chart_worker.render(ChartJob(_sleep_in_child, ("/c/AAPL.png",), {}, "AAPL", None))
    assert out.chart_path == "/c/AAPL.png" and chart_worker._failures == 1
    assert chart_worker._pool is None
    for proc in procs:
        proc.join(10)
        assert not proc.is_alive()


def test_a_crashed_worker_falls_back_and_the_next_render_gets_a_new_one(tmp_path):
    out = chart_worker.render(ChartJob(_exit_in_child, ("/c/AAPL.png",), {}, "AAPL", None))
    assert out.chart_path == "/c/AAPL.png" and chart_worker._failures == 1
    assert chart_worker._pool is None
    chart_worker.begin_scan()
    assert _worker_render(ChartJob(_draw, ("/c/MSFT.png",), {}, "MSFT", None)).chart_path == "/c/MSFT.png"


def test_shutdown_leaves_no_child_alive(tmp_path):
    chart_worker.begin_scan(warm=True)
    _worker_render(ChartJob(_draw, ("/c/AAPL.png",), {}, "AAPL", None))
    procs = list(chart_worker._pool._processes.values())
    assert procs and all(proc.is_alive() for proc in procs)
    chart_worker.shutdown()
    for proc in procs:
        proc.join(10)
        assert not proc.is_alive()
    assert not [child for child in multiprocessing.active_children() if child in procs]
```

- [ ] **Step 2: Run the file**

Run: `python scripts/dev/testrun.py file tests/charts/test_chart_worker_parity.py`
Expected: PASS (7 tests). It takes tens of seconds, mostly worker spawns. If a parity test fails with `rendered by the fallback, not the worker`, read the `scan.chart_worker.*` log line it produced before touching the assertion. A pickling or import error in the child is a real defect in V273-9/9b and is fixed there.

- [ ] **Step 3: Confirm the slow marker keeps it out of the fast tier**

Run: `python -m pytest tests/charts/test_chart_worker_parity.py -m "not slow" -q`
Expected: `7 deselected`, nothing run (the `pytestmark = pytest.mark.slow` line is what `testrun.py fast` filters on).

- [ ] **Step 4: Commit**

```bash
git add tests/charts/test_chart_worker_parity.py
git commit -m "test(v273): real chart worker -- pixel parity, frame identity, kill, crash, clean shutdown (V273-11)"
```

