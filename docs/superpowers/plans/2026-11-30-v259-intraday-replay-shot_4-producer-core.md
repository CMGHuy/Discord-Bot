# v259 Plan B — Part 4: the producer core (refusals, arms, loading, month checkpoints, rows and pairing)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-30-v259-intraday-market-trend-gate-design.md](../specs/2026-11-30-v259-intraday-market-trend-gate-design.md) (§ 4.1 checkpointing, § 4.2, § 4.3, with the § 4.5 corrections winning)
**Index:** [2026-11-30-v259-intraday-replay-shot_0-index.md](2026-11-30-v259-intraday-replay-shot_0-index.md) — Goal, Global Constraints, Contracts, Parallelisation and the task ledger live there; every task below implicitly includes its Global Constraints.

Parts 1–3 built the hourly replay and proved it has no lookahead. This part
builds the bespoke producer that runs it for the shot, and the first half of
its statistics:

- **V259B-11** creates `scripts/backtest/measure_intraday_trend.py` with the
  refusals a run needs before a single bar is replayed. It refuses without a
  committed v259 pre-registration, and it checks its own provenance stamp,
  since `--bespoke-instrument` switches `validate_component`'s check off
  (§ 4.5 item 7). **V259B-11b** sets each arm through config and the four
  disclosed reader neighbours through the reader's module constants, restoring
  both. It loads the PIT store per ticker and year (§ 4.5 item 14).
- **V259B-12** saves and restores the lane state that spans months
  (confirmation store, `open_until`) in one file per (run, calendar month).
  **V259B-12b** runs the whole universe one month at a time on top of those
  files. A restart skips finished months and continues their lane, and a
  resumed run equals an uninterrupted one, row for row, on the real replay.
- **V259B-13** (rows, the baseline-versus-gated join, Stage −1 counts,
  re-pricing) is in part 4b
  ([`_4b-rows-and-pairing.md`](2026-11-30-v259-intraday-replay-shot_4b-rows-and-pairing.md)),
  which keeps this file under 1500 lines.

Part 5 (V259B-14..V259B-17) builds the clauses, strata, stage runners, CLI
and ledger rows on top of these.

### Task V259B-11: Producer: the pre-registration refusal and the producer's own stamp check

**Model:** opus — the producer's own refusals are the only stamp check the bespoke instrument keeps; a check that lets window contact, a narrow universe or an uncommitted pre-registration through contaminates the one budgeted shot.

**Files:**
- Create: `scripts/backtest/measure_intraday_trend.py`
- Create: `tests/backtest_scripts/test_measure_intraday_trend.py`

**Interfaces:**
- Consumes (existing): `arms.windows` (`resolve`, `VALIDATION_START` = `"2024-01-01"`, `ALL_HORIZONS`, `PILOT_TICKERS` = 10), `arms.provenance` (`R_BASIS_KEY`, `git_head`); precedent `measure_confluence_limit.require_preregistration` / `_committed`.
- Produces (index § Contracts, final): `PREREG_SUFFIX`, `BESPOKE_REASON`, `RUN_ARMS`, `LANES`, `NEIGHBOURS`, `RunSpec(arm, lane, window, reader=(), tickers=None)` with `tag()`, `require_preregistration(path)`, `stamp_refusal(blob, *, stage)`. V259B-11b adds `arm_config`, `reader_constants`, `load_frames`.
- Produces (public helpers V259B-11b, V259B-12 and part 5 use; recorded in findings): `ROOT`, `RESULTS` (`docs/superpowers/results/v259`), `CHECKPOINTS` (`logs/v259-ckpt`), `PRODUCER_STAGE` (`{"-1": "pilot", "0": "selection", "1": "selection", "2": "walkforward", "3": "validation"}`), `EXTRA_MODES` (`("broad", "isolated")`), `NEIGHBOUR_READERS` (each neighbour as a sorted `(name, value)` tuple, the form `RunSpec.reader` takes), `data_until(window) -> str`, `stage_window(stage) -> tuple[str, str]`, `stage_stamp(*, stage, window, universe, universe_full, horizons, baseline_hash, gated_hash, preregistration) -> dict`. Private: `_refuse`, `_committed(path)`.

The rules (Global Constraints "Bespoke instrument", "Arms are separate runs"; § 4.5 items 5 and 7):
- **Pre-registration:** the path must end in `-v259-preregistration.md`, exist, be tracked in git and be clean against `HEAD`. Tokens: `refused:no-preregistration`, `refused:uncommitted-preregistration`.
- **The stamp** is the producer's own, not measure_arms'. `stage_stamp` writes the bespoke reason, `r_basis` `"net"` (§ 4.5 item 3), the signal window, `data_until`, the run universe with the full universe beside it, the horizons and both engine hashes. `stamp_refusal` checks in this order:
  - `refused:window-contact`: stages −1..2 whose signal window or data reach 2024-01-01;
  - `refused:engine-hash`: baseline and gated `provenance.code_hash()` missing or unequal;
  - `refused:narrow-universe`: stages 0..3 not on the full universe; Stage −1 not on its first 10 tickers (`windows.universe_for` order);
  - `refused:narrow-horizons`: not all 10 horizons, at every stage.

  A blob without a stamp is `refused:unstamped`.
- **Data never touches VALIDATION before Stage 3.** `data_until` is 2023-12-31 for every window ending before 2024-01-01: exits may walk past the window end, never into VALIDATION. For VALIDATION it is the window end.
- **Runs:** `RunSpec("long", "extra", ...)` is refused, since the extra lane is bearish-only. A reader other than `()` or one of the four disclosed neighbours is refused.

- [ ] **Step 1: Write the failing tests**

Create `tests/backtest_scripts/test_measure_intraday_trend.py`:

```python
"""V259B-11/11b: the v259 producer's refusals, own stamp check, arm config, reader
neighbours and PIT loading. No replay runs here; training data is faked."""
import subprocess

import pytest

import measure_intraday_trend as mit      # tests/backtest_scripts/conftest.py puts scripts/backtest on sys.path
from swingbot.core.backtesting.arms.windows import ALL_HORIZONS

PREREG = "2026-12-04-v259-preregistration.md"
FULL = [f"T{i:02d}" for i in range(12)]
TRAIN = ("2018-06-01", "2022-12-31")


def _git(repo, *args):
    hermetic = ["-c", "user.name=v259-test", "-c", "user.email=v259@test.invalid",
                "-c", "commit.gpgsign=false", "-c", "core.hooksPath="]
    subprocess.run(["git", *hermetic, *args], cwd=repo, check=True, capture_output=True)


def _blob(stage="0", **override):
    stamp = mit.stage_stamp(stage=stage, window=mit.stage_window(stage),
                            universe=FULL[:10] if stage == "-1" else FULL, universe_full=FULL,
                            horizons=ALL_HORIZONS, baseline_hash="h1", gated_hash="h1",
                            preregistration=PREREG)
    stamp.update(override)
    return {"provenance": stamp}


# --- pre-registration ----------------------------------------------------------------

def test_a_missing_or_foreign_preregistration_is_refused(tmp_path):
    with pytest.raises(SystemExit, match="refused:no-preregistration"):
        mit.require_preregistration(None)
    foreign = tmp_path / "2026-11-06-v212-preregistration.md"
    foreign.write_text("frozen", encoding="utf-8")
    with pytest.raises(SystemExit, match="refused:no-preregistration"):
        mit.require_preregistration(foreign)
    with pytest.raises(SystemExit, match="refused:no-preregistration"):
        mit.require_preregistration(tmp_path / PREREG)            # not on disk


def test_the_preregistration_must_be_tracked_and_clean_in_git(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q")
    record = tmp_path / PREREG
    record.write_text("frozen", encoding="utf-8")
    monkeypatch.setattr(mit, "ROOT", tmp_path)
    with pytest.raises(SystemExit, match="refused:uncommitted-preregistration"):
        mit.require_preregistration(record)                       # untracked
    _git(tmp_path, "add", record.name)
    _git(tmp_path, "commit", "-q", "-m", "freeze")
    assert mit.require_preregistration(record) is None
    record.write_text("edited after the freeze", encoding="utf-8")
    with pytest.raises(SystemExit, match="refused:uncommitted-preregistration"):
        mit.require_preregistration(record)                       # tracked but dirty


# --- the producer's own stamp check ----------------------------------------------------

@pytest.mark.parametrize("stage", ["-1", "0", "1", "2", "3"])
def test_a_clean_stamp_passes_at_every_stage(stage):
    assert mit.stamp_refusal(_blob(stage), stage=stage) is None


def test_the_stamp_records_the_bespoke_instrument_and_net_r():
    stamp = _blob("0")["provenance"]
    assert stamp["bespoke_instrument"] == mit.BESPOKE_REASON == "hourly intraday cadence (v259)"
    assert stamp["r_basis"] == "net" and stamp["funnel_window"] == "selection"
    assert stamp["signal_window"] == list(TRAIN) and stamp["data_until"] == "2023-12-31"
    assert stamp["engine_hash"] == {"baseline": "h1", "gated": "h1"}
    assert stamp["preregistration"] == PREREG
    assert mit.stage_window("2") == ("2021-01-01", "2023-12-31")


def test_data_never_reaches_validation_before_stage_3():
    assert mit.data_until(TRAIN) == "2023-12-31"
    assert mit.data_until(("2021-01-01", "2023-12-31")) == "2023-12-31"
    assert mit.data_until(("2024-01-01", "2025-12-31")) == "2025-12-31"


def test_window_contact_is_refused_before_stage_3():
    assert mit.stamp_refusal(_blob("2", signal_window=["2021-01-01", "2024-01-02"]),
                             stage="2") == "refused:window-contact"
    assert mit.stamp_refusal(_blob("1", data_until="2024-06-30"), stage="1") == "refused:window-contact"
    assert mit.stamp_refusal(_blob("3"), stage="3") is None


def test_unequal_or_missing_engine_hashes_are_refused():
    assert mit.stamp_refusal(_blob("0", engine_hash={"baseline": "h1", "gated": "h2"}),
                             stage="0") == "refused:engine-hash"
    assert mit.stamp_refusal(_blob("0", engine_hash={"baseline": "", "gated": ""}),
                             stage="0") == "refused:engine-hash"


def test_a_narrow_universe_is_refused_and_the_pilot_is_its_first_ten():
    assert mit.stamp_refusal(_blob("0", universe=FULL[:-1]), stage="0") == "refused:narrow-universe"
    assert mit.stamp_refusal(_blob("-1", universe=FULL[1:11]), stage="-1") == "refused:narrow-universe"
    assert mit.stamp_refusal(_blob("-1", universe=FULL), stage="-1") == "refused:narrow-universe"


@pytest.mark.parametrize("stage", ["-1", "2"])
def test_narrow_horizons_are_refused_at_every_stage(stage):
    assert mit.stamp_refusal(_blob(stage, horizons=list(ALL_HORIZONS[:-1])),
                             stage=stage) == "refused:narrow-horizons"


def test_the_checks_run_in_order_and_an_unstamped_blob_is_refused():
    both = _blob("2", signal_window=["2021-01-01", "2024-01-02"],
                 engine_hash={"baseline": "h1", "gated": "h2"})
    assert mit.stamp_refusal(both, stage="2") == "refused:window-contact"
    assert mit.stamp_refusal({}, stage="0") == "refused:unstamped"
    with pytest.raises(ValueError, match="stage"):
        mit.stamp_refusal(_blob("0"), stage="4")


# --- runs ------------------------------------------------------------------------------

def test_a_run_tag_names_arm_lane_window_neighbour_and_width():
    assert mit.RunSpec("baseline", "base", TRAIN).tag() == "baseline-base-2018-06-01_2022-12-31"
    run = mit.RunSpec("short", "extra", TRAIN, reader=mit.NEIGHBOUR_READERS[0],
                      tickers=tuple(FULL[:10]))
    assert run.tag() == "short-extra-2018-06-01_2022-12-31-EMA_FAST8-EMA_SLOW21-n10"
    assert mit.NEIGHBOUR_READERS == ((("EMA_FAST", 8), ("EMA_SLOW", 21)), (("EMA_FAST", 9), ("EMA_SLOW", 26)),
                                     (("CONFIRM_BARS", 1),), (("CONFIRM_BARS", 3),))


@pytest.mark.parametrize("fields", [
    dict(arm="both", lane="base"), dict(arm="long", lane="sideways"),
    dict(arm="long", lane="extra"), dict(arm="short", lane="base", reader=(("EMA_FAST", 7),))])
def test_a_run_outside_the_registration_is_refused(fields):
    with pytest.raises(ValueError):
        mit.RunSpec(window=TRAIN, **fields)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/backtest_scripts/test_measure_intraday_trend.py`
Expected: collection error, `ModuleNotFoundError: No module named 'measure_intraday_trend'`.

- [ ] **Step 3: Write the producer's refusals**

Create `scripts/backtest/measure_intraday_trend.py`:

```python
"""v259 Plan B: the bespoke producer for the intraday trend gate shot.

The hourly replay (``scan_replay`` cadence ``hourly``) is not measure_arms.py's
standard producer, so the arms go to ``validate_component.py
--bespoke-instrument "hourly intraday cadence (v259)"``, which switches the
funnel's stamp check off. This producer refuses on its own instead (spec
§ 4.5 item 7): no committed v259 pre-registration, window contact with
VALIDATION, unequal engine hashes, a narrow universe or narrow horizons.

One run is one (arm, lane): ``baseline`` (gate off), ``long`` (on, long true)
or ``short`` (on, short true), over the base lane or the SHORT extra lane.
"""
from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from swingbot.core.backtesting.arms import provenance, windows  # noqa: E402

PREREG_SUFFIX = "-v259-preregistration.md"
BESPOKE_REASON = "hourly intraday cadence (v259)"
PRODUCER = "measure_intraday_trend"
RESULTS = ROOT / "docs" / "superpowers" / "results" / "v259"
CHECKPOINTS = ROOT / "logs" / "v259-ckpt"
RUN_ARMS = ("baseline", "long", "short")
LANES = ("base", "extra")
NEIGHBOURS = ({"EMA_FAST": 8, "EMA_SLOW": 21}, {"EMA_FAST": 9, "EMA_SLOW": 26},
              {"CONFIRM_BARS": 1}, {"CONFIRM_BARS": 3})
#: Each disclosed neighbour in the form RunSpec.reader takes; () is the frozen reader.
NEIGHBOUR_READERS = tuple(tuple(sorted(n.items())) for n in NEIGHBOURS)
#: The funnel window each producer stage runs on (arms/windows.py, spec § 4.5 item 5).
PRODUCER_STAGE = {"-1": "pilot", "0": "selection", "1": "selection", "2": "walkforward",
                  "3": "validation"}
#: The SHORT extra lane's weakness modes, frozen in the pre-registration.
EXTRA_MODES = ("broad", "isolated")


@dataclass(frozen=True)
class RunSpec:
    arm: str                                   # RUN_ARMS
    lane: str                                  # LANES
    window: tuple[str, str]
    reader: tuple[tuple[str, int], ...] = ()   # one of NEIGHBOUR_READERS; () = frozen constants
    tickers: tuple[str, ...] | None = None     # None = the full universe

    def __post_init__(self):
        if self.arm not in RUN_ARMS or self.lane not in LANES:
            raise ValueError(f"unknown run {self.arm!r}/{self.lane!r}; expected {RUN_ARMS} x {LANES}")
        if self.arm == "long" and self.lane == "extra":
            raise ValueError("the long arm reads the base lane only; the extra lane is bearish-only")
        if self.reader not in ((),) + NEIGHBOUR_READERS:
            raise ValueError(f"reader {self.reader!r} is not a disclosed neighbour")

    def tag(self) -> str:
        parts = [self.arm, self.lane, f"{self.window[0]}_{self.window[1]}"]
        parts += [f"{name}{value}" for name, value in self.reader]
        if self.tickers is not None:
            parts.append(f"n{len(self.tickers)}")
        return "-".join(parts)


# --- the pre-registration ----------------------------------------------------------

def _refuse(token: str, detail: str):
    raise SystemExit(f"{token} -- {detail}")


def _committed(path: Path) -> bool:
    tracked = subprocess.run(["git", "ls-files", "--error-unmatch", str(path)], cwd=ROOT,
                             capture_output=True)
    clean = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", str(path)], cwd=ROOT,
                           capture_output=True)
    return tracked.returncode == 0 and clean.returncode == 0


def require_preregistration(path) -> None:
    """Every compute refuses before the v259 pre-registration is committed."""
    if path is None or not Path(path).name.endswith(PREREG_SUFFIX) or not Path(path).exists():
        _refuse("refused:no-preregistration", f"pass the committed v259 pre-registration, got {path}")
    if not _committed(Path(path).resolve()):
        _refuse("refused:uncommitted-preregistration", f"commit {path} before any compute")


# --- the producer's own stamp --------------------------------------------------------

def data_until(window) -> str:
    """The last bar a run reads: the day before VALIDATION for every earlier window (exits
    walk past the window end, never into VALIDATION); the window end for VALIDATION."""
    if window[1] < windows.VALIDATION_START:
        return (date.fromisoformat(windows.VALIDATION_START) - timedelta(days=1)).isoformat()
    return window[1]


def _producer_stage(stage: str) -> str:
    if stage not in PRODUCER_STAGE:
        raise ValueError(f"unknown stage {stage!r}; expected one of {sorted(PRODUCER_STAGE)}")
    return PRODUCER_STAGE[stage]


def stage_window(stage: str) -> tuple[str, str]:
    return tuple(windows.resolve(_producer_stage(stage)).signal_window)


def stage_stamp(*, stage, window, universe, universe_full, horizons, baseline_hash, gated_hash,
                preregistration) -> dict:
    return {"producer": PRODUCER, "bespoke_instrument": BESPOKE_REASON, "stage": stage,
            "funnel_window": _producer_stage(stage), "signal_window": list(window),
            "data_until": data_until(window), "universe": sorted(universe),
            "universe_full": sorted(universe_full), "universe_count": len(universe),
            "horizons": list(horizons), "engine_hash": {"baseline": baseline_hash, "gated": gated_hash},
            "extra_modes": list(EXTRA_MODES),
            "preregistration": None if preregistration is None else str(preregistration),
            provenance.R_BASIS_KEY: "net", "git_head": provenance.git_head()}


def _window_contact(stamp, stage) -> bool:
    reach = max(stamp["signal_window"][1], stamp["data_until"])
    return stage != "3" and reach >= windows.VALIDATION_START


def _engine_hash(stamp, stage) -> bool:
    hashes = stamp.get("engine_hash") or {}
    return not hashes.get("baseline") or hashes.get("baseline") != hashes.get("gated")


def _narrow_universe(stamp, stage) -> bool:
    full = sorted(stamp["universe_full"])
    wanted = full[:windows.PILOT_TICKERS] if stage == "-1" else full
    return sorted(stamp["universe"]) != wanted


def _narrow_horizons(stamp, stage) -> bool:
    return list(stamp["horizons"]) != list(windows.ALL_HORIZONS)


_STAMP_CHECKS = (("refused:window-contact", _window_contact), ("refused:engine-hash", _engine_hash),
                 ("refused:narrow-universe", _narrow_universe),
                 ("refused:narrow-horizons", _narrow_horizons))


def stamp_refusal(blob: dict, *, stage: str) -> str | None:
    """The checks --bespoke-instrument turns off in validate_component, run here: the first
    refusal token in _STAMP_CHECKS order, or None."""
    _producer_stage(stage)
    stamp = blob.get("provenance")
    if not stamp:
        return "refused:unstamped"
    for token, broken in _STAMP_CHECKS:
        if broken(stamp, stage):
            return token
    return None
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/backtest_scripts/test_measure_intraday_trend.py`
Expected: all pass, `0 failed`.

- [ ] **Step 5: Complexity and syntax**

Run: `python scripts/dev/complexity_gate.py` and `python -m py_compile scripts/backtest/measure_intraday_trend.py`
Expected: the gate passes (`RunSpec.__post_init__` 6, `stamp_refusal` 4); no syntax error.

- [ ] **Step 6: Commit**

```bash
git add scripts/backtest/measure_intraday_trend.py tests/backtest_scripts/test_measure_intraday_trend.py
git commit -m "feat(v259): intraday trend producer -- pre-registration refusal and its own stamp check (V259B-11)"
```

### Task V259B-11b: Producer: arm config, reader neighbours, universe, PIT loading

**Model:** opus — a reader neighbour or an arm that leaks past its run, or a load that reads bars past the cut, silently changes every later run's evidence.

**Files:**
- Modify: `scripts/backtest/measure_intraday_trend.py` (imports, `ARM_CONFIG`, `_READER_NAMES`, `arm_config`, `reader_constants`, `universe`, `_symbols`, `_select`, `_year_slice`, `load_frames`, module docstring)
- Modify: `tests/backtest_scripts/test_measure_intraday_trend.py`

**Interfaces:**
- Consumes (V259B-11): `RUN_ARMS`, `NEIGHBOUR_READERS`, `RunSpec`. (Plan A, interface only): `swingbot/core/market/intraday_trend.py` module constants `EMA_FAST`, `EMA_SLOW`, `CONFIRM_BARS`, `MIN_HISTORY_BARS` (= `EMA_SLOW * 3`), read by `classify` at call time; `config.INTRADAY_TREND_MODE / _LONG / _SHORT` (`tests/conftest.py` pins `off`, `False`, `False`). Existing: `arms.knobs.apply_knobs(delta)` (context manager, restores), `training_data.select(name, store, until)` / `load_daily(ticker)` / `load_intraday(ticker, timeframe, session)`, `history_store.PIT` (`"pit"`), `measure_arms._available()` / `_in_training_data(symbol, available)` / `population_symbols()`, `run_backtest_range._tickers_for_run(universe)`.
- Produces (index § Contracts, final): `arm_config(arm)`, `reader_constants(overrides)`, `load_frames(tickers, years, *, until) -> (daily, bars_15m)`. Public helpers (findings): `ARM_CONFIG`, `universe() -> list[str]`. Private, used by V259B-12: `_symbols(run) -> list[str]`, `_select(until)`.

The rules (Global Constraints "Arms are separate runs", "Frozen reader constants", "Checkpoints"; § 4.5 item 14):
- **Arms:** `baseline` is `INTRADAY_TREND_MODE` `off` with both booleans false; `long` is `on` with long true; `short` is `on` with short true. Restored after the run, even on an exception.
- **Reader neighbours:** only the four disclosed neighbours, or none, may be patched. Patching `EMA_SLOW` also patches `MIN_HISTORY_BARS` to `EMA_SLOW × 3`, the spec § 1 short-history rule. Every value is restored, even on an exception.
- **Universe:** the base lane runs on the funnel's full universe, the watchlist tickers the selected training data holds. That is `measure_arms.cached_universe`'s watchlist source, read directly so `MEASURE_ARMS_UNIVERSE` cannot change it. The SHORT extra lane adds the point-in-time S&P 500 members outside it per date, through `universe.short_snapshot(D, live=False)`, as live does. A run loads its base tickers plus `measure_arms.population_symbols()` (PIT members, sector ETFs, SPY).
- **Loading:** `load_frames` selects the PIT store at `until` before any bar is read. Then, per ticker, it loads the daily frame (cut at `until` by the selection) and the 15-minute RTH frame, keeping only the 15-minute rows of `years`. A ticker without daily bars is dropped entirely, with no 15-minute read. One without 15-minute bars in `years` keeps its daily frame only. The half-day trim is not done here: `scan_replay_intraday.session_bars` trims by `session_hours` (§ 4.5 item 1).

- [ ] **Step 1: Write the failing tests**

In `tests/backtest_scripts/test_measure_intraday_trend.py`, replace the import block with:

```python
import subprocess

import pandas as pd
import pytest

import measure_arms
import measure_intraday_trend as mit      # tests/backtest_scripts/conftest.py puts scripts/backtest on sys.path
import run_backtest_range
from swingbot import config
from swingbot.core.backtesting.arms.windows import ALL_HORIZONS
from swingbot.core.market import intraday_trend
```

Add `FROZEN = (9, 21, 2, 63)` after `TRAIN`, and append:

```python
# --- arms and reader neighbours ----------------------------------------------------------

def _reader():
    return (intraday_trend.EMA_FAST, intraday_trend.EMA_SLOW, intraday_trend.CONFIRM_BARS,
            intraday_trend.MIN_HISTORY_BARS)


def _gate_config():
    return config.INTRADAY_TREND_MODE, config.INTRADAY_TREND_LONG, config.INTRADAY_TREND_SHORT


@pytest.mark.parametrize("arm, expected", [("baseline", ("off", False, False)),
                                           ("long", ("on", True, False)),
                                           ("short", ("on", False, True))])
def test_each_arm_sets_the_gate_through_config_and_restores_it(arm, expected, monkeypatch):
    monkeypatch.setattr(config, "INTRADAY_TREND_MODE", "shadow")
    monkeypatch.setattr(config, "INTRADAY_TREND_LONG", True)
    monkeypatch.setattr(config, "INTRADAY_TREND_SHORT", True)
    with mit.arm_config(arm):
        assert _gate_config() == expected
    assert _gate_config() == ("shadow", True, True)
    with pytest.raises(RuntimeError), mit.arm_config(arm):
        raise RuntimeError("crash mid-run")
    assert _gate_config() == ("shadow", True, True)


def test_an_unknown_arm_is_refused():
    with pytest.raises(ValueError, match="arm"):
        with mit.arm_config("both"):
            pass


def test_no_neighbour_leaves_the_frozen_reader():
    with mit.reader_constants(()):
        assert _reader() == FROZEN
    assert _reader() == FROZEN


@pytest.mark.parametrize("neighbour", mit.NEIGHBOUR_READERS)
def test_each_disclosed_neighbour_is_patched_and_restored(neighbour):
    with mit.reader_constants(neighbour):
        values = dict(zip(("EMA_FAST", "EMA_SLOW", "CONFIRM_BARS", "MIN_HISTORY_BARS"), _reader()))
        for name, value in neighbour:
            assert values[name] == value
        assert values["MIN_HISTORY_BARS"] == 3 * values["EMA_SLOW"]
    assert _reader() == FROZEN
    with pytest.raises(RuntimeError), mit.reader_constants(neighbour):
        raise RuntimeError("crash mid-run")
    assert _reader() == FROZEN


def test_an_undisclosed_reader_value_is_refused_and_nothing_moves():
    with pytest.raises(ValueError, match="disclosed"):
        with mit.reader_constants((("EMA_FAST", 10),)):
            pass
    assert _reader() == FROZEN


# --- universe and loading ------------------------------------------------------------------

def test_the_universe_is_the_watchlist_the_training_data_holds(monkeypatch):
    monkeypatch.setenv("MEASURE_ARMS_UNIVERSE", "cache")          # never widens the base lane
    monkeypatch.setattr(run_backtest_range, "_tickers_for_run", lambda universe: ["BBB", "AAA", "NOPE"])
    monkeypatch.setattr(measure_arms, "_available", lambda: {"AAA", "BBB", "ZZZ"})
    assert mit.universe() == ["AAA", "BBB"]


def test_a_run_loads_its_base_tickers_plus_the_replay_population(monkeypatch):
    monkeypatch.setattr(measure_arms, "population_symbols", lambda: ["SPY", "XLK", "ZZZ"])
    assert mit._symbols(mit.RunSpec("baseline", "base", TRAIN, tickers=("AAA", "SPY"))) == \
        ["AAA", "SPY", "XLK", "ZZZ"]
    monkeypatch.setattr(mit, "universe", lambda: ["BBB"])
    assert mit._symbols(mit.RunSpec("baseline", "base", TRAIN)) == ["BBB", "SPY", "XLK", "ZZZ"]


def _bars(*days):
    index = pd.DatetimeIndex([pd.Timestamp(f"{day} {t}") for day in days for t in ("09:30", "09:45")])
    return pd.DataFrame({"Open": 1.0, "High": 1.0, "Low": 1.0, "Close": 1.0, "Volume": 1.0}, index=index)


def test_frames_load_from_the_pit_store_per_ticker_and_year(monkeypatch):
    calls = []
    daily = pd.DataFrame({"Close": [1.0, 2.0]}, index=pd.to_datetime(["2020-12-31", "2021-01-04"]))
    tapes = {"AAA": _bars("2020-12-31", "2021-01-04"), "OLD": _bars("2019-05-01")}

    def select(name=None, store=None, until=None):
        calls.append(("select", name, store, until))

    def load_daily(ticker):
        calls.append(("daily", ticker))
        return None if ticker == "GONE" else daily

    def load_intraday(ticker, timeframe, session="rth"):
        calls.append(("bars", ticker, timeframe, session))
        return tapes.get(ticker)

    monkeypatch.setattr(mit.training_data, "select", select)
    monkeypatch.setattr(mit.training_data, "load_daily", load_daily)
    monkeypatch.setattr(mit.training_data, "load_intraday", load_intraday)
    frames, bars = mit.load_frames(["AAA", "GONE", "OLD", "NONE"], (2021,), until="2023-12-31")
    assert calls[0] == ("select", "alpaca", "pit", "2023-12-31")
    assert ("bars", "GONE", "15min", "rth") not in calls             # no daily, no 15-minute read
    assert sorted(frames) == ["AAA", "NONE", "OLD"]
    assert sorted(bars) == ["AAA"]                                    # OLD has no 2021 bar
    assert bars["AAA"].index.year.unique().tolist() == [2021] and len(bars["AAA"]) == 2
    _, both = mit.load_frames(["AAA"], (2020, 2021), until="2023-12-31")
    assert len(both["AAA"]) == 4
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/backtest_scripts/test_measure_intraday_trend.py`
Expected: the V259B-11 tests pass; the new ones fail with `AttributeError: module 'measure_intraday_trend' has no attribute 'arm_config'` (and `reader_constants`, `universe`, `_symbols`, `training_data`).

- [ ] **Step 3: Add arms, neighbours and loading**

In `scripts/backtest/measure_intraday_trend.py`, replace the import block with:

```python
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from swingbot.core.backtesting.arms import provenance, windows  # noqa: E402
from swingbot.core.backtesting.arms.knobs import apply_knobs  # noqa: E402
from swingbot.core.market import intraday_trend  # noqa: E402
from swingbot.core.marketdata import history_store, training_data  # noqa: E402
```

After `EXTRA_MODES`, add:

```python
ARM_CONFIG = {
    "baseline": {"INTRADAY_TREND_MODE": "off", "INTRADAY_TREND_LONG": False, "INTRADAY_TREND_SHORT": False},
    "long": {"INTRADAY_TREND_MODE": "on", "INTRADAY_TREND_LONG": True, "INTRADAY_TREND_SHORT": False},
    "short": {"INTRADAY_TREND_MODE": "on", "INTRADAY_TREND_LONG": False, "INTRADAY_TREND_SHORT": True},
}
_READER_NAMES = ("EMA_FAST", "EMA_SLOW", "CONFIRM_BARS", "MIN_HISTORY_BARS")
```

Append at the end of the module:

```python
# --- arms and reader neighbours ------------------------------------------------------

@contextmanager
def arm_config(arm: str):
    """The arm's gate settings for the whole run, restored afterwards."""
    if arm not in ARM_CONFIG:
        raise ValueError(f"unknown arm {arm!r}; expected one of {RUN_ARMS}")
    with apply_knobs(ARM_CONFIG[arm]):
        yield


@contextmanager
def reader_constants(overrides):
    """A disclosed neighbour's reader constants (never selectable), restored afterwards.
    EMA_SLOW also moves MIN_HISTORY_BARS: short history is EMA_SLOW x 3 closed bars."""
    overrides = tuple(overrides)
    if overrides not in ((),) + NEIGHBOUR_READERS:
        raise ValueError(f"{overrides!r} is not one of the disclosed neighbours {NEIGHBOUR_READERS}")
    patch = dict(overrides)
    if "EMA_SLOW" in patch:
        patch["MIN_HISTORY_BARS"] = patch["EMA_SLOW"] * 3
    saved = {name: getattr(intraday_trend, name) for name in _READER_NAMES}
    try:
        for name, value in patch.items():
            setattr(intraday_trend, name, value)
        yield
    finally:
        for name, value in saved.items():
            setattr(intraday_trend, name, value)


# --- universe and loading --------------------------------------------------------------

def universe() -> list[str]:
    """The funnel's full universe: the watchlist tickers the selected training data holds
    (measure_arms.cached_universe's watchlist source, whatever MEASURE_ARMS_UNIVERSE says).
    The SHORT extra lane adds the point-in-time members outside it per date, as live does."""
    from measure_arms import _available, _in_training_data
    from run_backtest_range import _tickers_for_run
    available = _available()
    return sorted(t for t in _tickers_for_run(None) if _in_training_data(t, available))


def _symbols(run: RunSpec) -> list[str]:
    """Every symbol a run loads: its base tickers plus the replay population (PIT members,
    sector ETFs, the benchmark)."""
    import measure_arms
    base = run.tickers if run.tickers is not None else universe()
    return sorted(set(base) | set(measure_arms.population_symbols()))


def _select(until: str) -> None:
    training_data.select("alpaca", history_store.PIT, until)


def _year_slice(frame, years):
    if frame is None:
        return None
    kept = frame[frame.index.year.isin(list(years))]
    return kept if len(kept) else None


def load_frames(tickers, years: Sequence[int], *, until: str) -> tuple[dict, dict]:
    """(daily, 15-minute) frames from the PIT store cut at `until`: each ticker's daily frame
    and its RTH 15-minute rows of `years` only (naive New York, labelled at bar start)."""
    _select(until)
    daily, bars = {}, {}
    for ticker in tickers:
        frame = training_data.load_daily(ticker)
        if frame is None or frame.empty:
            continue
        daily[ticker] = frame
        intraday = _year_slice(training_data.load_intraday(ticker, "15min", "rth"), years)
        if intraday is not None:
            bars[ticker] = intraday
    return daily, bars
```

Append to the module docstring:

```text
The arm is set through config (ARM_CONFIG) and a disclosed reader neighbour
through ``intraday_trend``'s module constants; both are restored. Bars come
from the PIT store per ticker and year (spec § 4.5 item 14).
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/backtest_scripts/test_measure_intraday_trend.py`
Expected: all pass, `0 failed`.

- [ ] **Step 5: Complexity and syntax**

Run: `python scripts/dev/complexity_gate.py` and `python -m py_compile scripts/backtest/measure_intraday_trend.py`
Expected: the gate passes (`reader_constants` 5, `load_frames` 5); no syntax error.

- [ ] **Step 6: Commit**

```bash
git add scripts/backtest/measure_intraday_trend.py tests/backtest_scripts/test_measure_intraday_trend.py
git commit -m "feat(v259): intraday trend producer -- arm config, reader neighbours, universe, PIT loading (V259B-11b)"
```

### Task V259B-12: Carried lane state and the month unit files

**Model:** sonnet — mechanical checkpoint plumbing on a proven pattern (`measure_atr_band_stop`), with the lane-state seam fully specified here.

**Files:**
- Modify: `swingbot/core/scanning/scan_replay.py` (new `lane_state`, `restore_lane` after the `_Lane` helpers)
- Modify: `scripts/backtest/measure_intraday_trend.py` (imports, `HORIZONS`, `unit_names`, `_unit_window`, `_code_fingerprint`, `checkpoint_fingerprint`, `_plain`, `save_unit`, `load_units`)
- Create: `tests/backtest_scripts/test_measure_intraday_trend_checkpoint.py`

**Interfaces:**
- Consumes (V259B-11): `RunSpec`, `EXTRA_MODES`, `NEIGHBOUR_READERS`, `data_until`. (V259B-5): `ReplayAlert.issued_at / exit_at / r_net`, `_open_tickers`. Existing: `scan_replay._Lane`, `MemoryState` (`entries: dict[str, dict]`, JSON-able), `StateStore.confirm_or_update`, `provenance.code_hash()`.
- Produces (index § Contracts, final): `scan_replay.lane_state(lane) -> dict` (`{"name", "confirmations", "open_until"}`), `scan_replay.restore_lane(state) -> _Lane` (alerts and exclusions empty); `unit_names(window) -> list[str]` (`"YYYY-MM"`), `checkpoint_fingerprint(run) -> str`, `save_unit(directory, fingerprint, name, rows, lane)`, `load_units(directory, fingerprint, names) -> {name: {"rows", "lane"}}`. Helpers V259B-12b uses: `HORIZONS` (= `windows.ALL_HORIZONS`), `_unit_window(name, window)`, `_code_fingerprint()`, `_plain(value)`. Test helpers V259B-12b reuses: `_alert(day, n)`, `_run(**kw)`, `WINDOW`, `MONTHS`.

The rules (Global Constraints "Checkpoints"; spec § 4.1 "Checkpointing with carried state"; § 4.5 item 14):
- **The unit is one calendar month of one run over the whole universe.** Breadth over the base set and the extra lane's reference panel cross tickers, so ticker units are impossible. A month unit's window is the month clipped to the run window.
- **Carried state** is what `_Lane` holds across days: the confirmation store (`MemoryState.entries`) and `open_until` (exit stamps under `hourly`). The prior-open set is derived from `open_until`. Alerts and exclusions are a unit's output, never state. `restore_lane` copies, so a restored lane never aliases the saved dicts.
- **Files:** `<directory>/<YYYY-MM>.json` = `{"fingerprint", "rows", "lane"}`, written `.json.tmp` then `os.replace`d, numpy scalars as plain numbers. A stale (other fingerprint), corrupt, torn (`.tmp` only) or lane-less file is not a finished unit.
- **The fingerprint** hashes the run (arm, lane, window, reader, tickers), `HORIZONS`, `EXTRA_MODES`, `data_until` and `_code_fingerprint()`, which is `provenance.code_hash()` plus this script's bytes.

- [ ] **Step 1: Write the failing tests**

Create `tests/backtest_scripts/test_measure_intraday_trend_checkpoint.py`:

```python
"""V259B-12/12b: month checkpoints carry the lane state; a resumed run equals an
uninterrupted one. Mechanics run on a stateful fake replay; parity on the real one."""
import json

import numpy as np
import pytest

import measure_intraday_trend as mit
from swingbot.core.scanning import scan_replay

WINDOW = ("2019-11-15", "2020-02-10")
MONTHS = [("2019-11-15", "2019-11-30"), ("2019-12-01", "2019-12-31"),
          ("2020-01-01", "2020-01-31"), ("2020-02-01", "2020-02-10")]


def _alert(day, n):
    return scan_replay.ReplayAlert(
        lane="base", ticker="AAA", direction="bullish", source="confluence", mode=None,
        decision_date=day, horizon_key="4w", strategy="confluence", entry=100.0 + n, stop=99.0,
        target=103.0, planned_rr=3.0, outcome="win", r_multiple=1.0, exit_date=day,
        issued_at=f"{day}T10:30", exit_at=f"{day}T15:00", r_net=0.9)


def _run(**kw):
    return mit.RunSpec(kw.pop("arm", "baseline"), "base", WINDOW, tickers=("AAA",), **kw)


# --- the lane state and the unit files ---------------------------------------------------

def test_units_are_calendar_months_clipped_to_the_window():
    assert mit.unit_names(WINDOW) == ["2019-11", "2019-12", "2020-01", "2020-02"]
    assert [mit._unit_window(n, WINDOW) for n in mit.unit_names(WINDOW)] == MONTHS
    assert mit._unit_window("2020-02", ("2020-01-01", "2020-12-31")) == ("2020-02-01", "2020-02-29")
    assert mit.unit_names(("2021-03-04", "2021-03-04")) == ["2021-03"]


def test_the_lane_state_round_trips_through_json_and_keeps_confirming():
    lane = scan_replay._Lane(scan_replay.LANE_EXTRA, open_until={"AAA": "2019-01-04T11:15"})
    assert lane.confirmations.confirm_or_update("AAA|4w", "bearish", 2) is False
    lane.alerts.append(_alert("2019-01-04", 0))
    restored = scan_replay.restore_lane(json.loads(json.dumps(scan_replay.lane_state(lane))))
    assert (restored.name, restored.open_until) == (lane.name, lane.open_until)
    assert restored.confirmations.entries == lane.confirmations.entries
    assert restored.alerts == [] and restored.excluded == []
    restored.open_until["BBB"] = "2019-01-07T10:30"
    assert "BBB" not in lane.open_until                                # a copy, not an alias
    assert restored.confirmations.confirm_or_update("AAA|4w", "bearish", 2) is True


def test_an_empty_lane_has_an_empty_state():
    assert scan_replay.lane_state(scan_replay._Lane("base")) == {
        "name": "base", "confirmations": {}, "open_until": {}}


def test_unit_files_skip_stale_corrupt_torn_and_laneless_writes(tmp_path):
    mit.save_unit(tmp_path, "fp", "2019-01", [{"entry": np.float64(1.5), "n": np.int64(3)}], {"k": 1})
    (tmp_path / "2019-02.json").write_text("{not json", encoding="utf-8")
    mit.save_unit(tmp_path, "other", "2019-03", [], {})
    (tmp_path / "2019-04.json.tmp").write_text('{"fingerpr', encoding="utf-8")
    (tmp_path / "2019-05.json").write_text('{"fingerprint": "fp", "rows": []}', encoding="utf-8")
    names = ["2019-01", "2019-02", "2019-03", "2019-04", "2019-05", "2019-06"]
    assert mit.load_units(tmp_path, "fp", names) == {
        "2019-01": {"rows": [{"entry": 1.5, "n": 3}], "lane": {"k": 1}}}
    assert not list(tmp_path.glob("2019-01.json.tmp"))


def test_a_value_json_cannot_hold_is_refused(tmp_path):
    with pytest.raises(TypeError, match="not JSON-able"):
        mit.save_unit(tmp_path, "fp", "2019-01", [{"bad": object()}], {})


def test_the_fingerprint_moves_with_code_run_and_width(monkeypatch):
    monkeypatch.setattr(mit, "_code_fingerprint", lambda: "code-1")
    base = mit.checkpoint_fingerprint(_run())
    assert mit.checkpoint_fingerprint(_run()) == base
    others = [_run(arm="short"), _run(reader=mit.NEIGHBOUR_READERS[2]),
              mit.RunSpec("baseline", "base", WINDOW), mit.RunSpec("baseline", "extra", WINDOW),
              mit.RunSpec("baseline", "base", ("2019-11-15", "2020-02-11"), tickers=("AAA",))]
    assert base not in {mit.checkpoint_fingerprint(run) for run in others}
    monkeypatch.setattr(mit, "HORIZONS", ("4w",))
    assert mit.checkpoint_fingerprint(_run()) != base
    monkeypatch.setattr(mit, "HORIZONS", mit.windows.ALL_HORIZONS)
    monkeypatch.setattr(mit, "_code_fingerprint", lambda: "code-2")
    assert mit.checkpoint_fingerprint(_run()) != base
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/backtest_scripts/test_measure_intraday_trend_checkpoint.py`
Expected: failures with `AttributeError: module 'measure_intraday_trend' has no attribute 'unit_names'` (and `scan_replay` has no `lane_state`).

- [ ] **Step 3: The lane state in the replay**

In `swingbot/core/scanning/scan_replay.py`, directly after `_open_tickers` (V259B-5), add:

```python
def lane_state(lane: _Lane) -> dict:
    """What a lane carries from one checkpoint unit to the next (spec § 4.1): the
    confirmation store and the open-ticker map. Alerts and exclusions are the unit's
    output, never state. JSON-able: confirmation keys are strings, entries small dicts."""
    return {"name": lane.name,
            "confirmations": {key: dict(entry) for key, entry in lane.confirmations.entries.items()},
            "open_until": dict(lane.open_until)}


def restore_lane(state: dict) -> _Lane:
    """The inverse of lane_state: a lane that continues where the saved one stopped."""
    confirmations = MemoryState()
    confirmations.entries = {key: dict(entry) for key, entry in state["confirmations"].items()}
    return _Lane(state["name"], confirmations=confirmations, open_until=dict(state["open_until"]))
```

- [ ] **Step 4: Month units and their files**

In `scripts/backtest/measure_intraday_trend.py`, add `import calendar`, `import hashlib`, `import json` and `import os` to the standard-library imports. After `EXTRA_MODES`, add:

```python
#: Every horizon (the methodology's sample width); a test narrows it to its fixture's.
HORIZONS = windows.ALL_HORIZONS
```

Append at the end of the module:

```python
# --- month checkpoints with carried lane state (spec § 4.1, § 4.5 item 14) -----------

def unit_names(window) -> list[str]:
    """One unit per calendar month the window touches, "YYYY-MM", in order."""
    start, end = date.fromisoformat(window[0]), date.fromisoformat(window[1])
    names, year, month = [], start.year, start.month
    while (year, month) <= (end.year, end.month):
        names.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return names


def _unit_window(name: str, window) -> tuple[str, str]:
    year, month = int(name[:4]), int(name[5:])
    last = calendar.monthrange(year, month)[1]
    return max(window[0], f"{name}-01"), min(window[1], f"{name}-{last:02d}")


def _code_fingerprint() -> str:
    digest = hashlib.sha256(provenance.code_hash().encode())
    digest.update(Path(__file__).read_bytes())
    return digest.hexdigest()


def checkpoint_fingerprint(run: RunSpec) -> str:
    """A checkpoint never outlives an edit, another arm, window, neighbour or width."""
    key = json.dumps([run.arm, run.lane, list(run.window), [list(p) for p in run.reader],
                      None if run.tickers is None else list(run.tickers), list(HORIZONS),
                      list(EXTRA_MODES), data_until(run.window), _code_fingerprint()])
    return hashlib.sha256(key.encode()).hexdigest()


def _plain(value):
    """numpy scalars from the replay as plain JSON numbers."""
    item = getattr(value, "item", None)
    if item is None:
        raise TypeError(f"not JSON-able: {value!r}")
    return item()


def save_unit(directory, fingerprint: str, name: str, rows: list[dict], lane: dict) -> None:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    tmp = directory / f"{name}.json.tmp"
    tmp.write_text(json.dumps({"fingerprint": fingerprint, "rows": rows, "lane": lane},
                              default=_plain), encoding="utf-8")
    os.replace(tmp, directory / f"{name}.json")


def load_units(directory, fingerprint: str, names) -> dict[str, dict]:
    """Finished units of an earlier, interrupted run of the same replay."""
    done: dict = {}
    for name in names:
        try:
            blob = json.loads((Path(directory) / f"{name}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(blob, dict) and blob.get("fingerprint") == fingerprint and "lane" in blob:
            done[name] = {"rows": blob["rows"], "lane": blob["lane"]}
    return done
```

`save_unit` on an unserialisable value raises inside `json.dumps`, before anything is written, so no unit file appears.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/backtest_scripts/test_measure_intraday_trend_checkpoint.py`
Expected: all pass, `0 failed`.

Then: `python scripts/dev/testrun.py file tests/scanning/test_replay_hourly_fields.py` (the daily golden is unchanged by the two new functions).
Expected: `0 failed`.

- [ ] **Step 6: Complexity and syntax**

Run: `python scripts/dev/complexity_gate.py` and `python -m py_compile scripts/backtest/measure_intraday_trend.py swingbot/core/scanning/scan_replay.py`
Expected: the gate passes (`unit_names` 3, `load_units` 5); no syntax error.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/scanning/scan_replay.py scripts/backtest/measure_intraday_trend.py \
  tests/backtest_scripts/test_measure_intraday_trend_checkpoint.py
git commit -m "feat(v259): replay lane state and month checkpoint files for the intraday producer (V259B-12)"
```

### Task V259B-12b: The month-by-month build, resume, and parity on the real replay

**Model:** sonnet — the build composes V259B-11b's loading and V259B-12's files on the `measure_atr_band_stop` pattern; the parity test runs the real hourly replay on an existing fixture.

**Files:**
- Modify: `scripts/backtest/measure_intraday_trend.py` (imports, `_restored`, `_unit_rows`, `_year_frames`, `_replay_unit`, `_run_units`, `_write_rows`, `build`)
- Modify: `tests/backtest_scripts/test_measure_intraday_trend_checkpoint.py`

**Interfaces:**
- Consumes (V259B-11, V259B-11b, V259B-12): `RunSpec`, `CHECKPOINTS`, `EXTRA_MODES`, `HORIZONS`, `data_until`, `arm_config`, `reader_constants`, `load_frames`, `universe`, `_symbols`, `_select`, `unit_names`, `_unit_window`, `checkpoint_fingerprint`, `_plain`, `save_unit`, `load_units`, `scan_replay.lane_state` / `restore_lane`; test helpers `_alert`, `_run`, `WINDOW`, `MONTHS`. (V259B-6, V259B-8b): `replay_base_scan(frames, window, params, *, spec, lane=None)`, `replay_extra_short_scan(..., allowed_modes, lane=None)`, `ReplaySpec(cadence="hourly", intraday_bars=)`. Existing: `ScanParams.from_config()`; fixtures `sealed`, `gates`, `pit_universe`, autouse `_legacy_source`, `_frames()`, `BASE_TICKERS`, `HORIZONS` from `tests/backtesting/test_measure_short_universe.py`; `no_short_interest_queue`.
- Produces (index § Contracts, final): `build(run, *, out_dir, replay=None) -> list[dict]`. Helper part 5 may use: `_replay_unit(run, window, daily, bars, lane) -> _Lane` (the default `replay`; any `replay` takes the same arguments and returns the lane it continued).

The rules (Global Constraints "Checkpoints"; spec § 4.1; § 4.5 item 14):
- **Loading per year:** at the first month of each year, `load_frames(symbols, (year,))`. SPY's 15-minute frame also carries the prior year (a second `load_frames([SPY], (year - 1, year))`), so the reader has its ten-session history at the start of January. `_select(until)` runs before `_symbols`, which reads the training data.
- **Each month:** replay the month window, continuing the lane. Turn its alerts into rows and save the rows with `lane_state(lane)`. Clear `lane.alerts` and `lane.excluded`, which bounds memory and makes an uninterrupted run walk the same states a resumed one does. Then print `[<tag>] i/N (p%) <month>: n rows`.
- **Resume:** only the leading run of finished months is restored; a month after a gap is replayed, because its lane state would skip the gap. The lane continues from the last restored month's state, and the run prints `resuming: n/N units restored`.
- **Done:** rows go to `<out_dir>/rows/<run tag>.jsonl` (sorted keys, one row per line, `.tmp` then replaced). The checkpoint directory is removed and the rows are returned. The arm and the reader neighbour hold for the whole run.
- **Row shape:** `dataclasses.asdict(alert)` plus `"run": <run tag>` and `"r_basis": "net"`, numpy scalars as plain numbers. That is the same dict `intraday_trend_stats.alert_row` (V259B-13) writes.

- [ ] **Step 1: Write the failing tests**

In `tests/backtest_scripts/test_measure_intraday_trend_checkpoint.py`, replace the import block with:

```python
import json

import numpy as np
import pandas as pd
import pytest

import measure_intraday_trend as mit
from swingbot import config
from swingbot.core.market import intraday_trend
from swingbot.core.scanning import scan_replay
from tests.backtesting.test_measure_short_universe import (  # noqa: F401
    BASE_TICKERS, HORIZONS, _frames, _legacy_source, gates, pit_universe, sealed)
```

Append:

```python
# --- build: months in order, the lane carried, resume ------------------------------------

def _fake(calls, crash_at=None):
    """A replay whose output depends on the lane it is handed: a lost lane changes rows."""
    def replay(run, window, daily, bars, lane):
        if crash_at is not None and len(calls) == crash_at:
            raise RuntimeError("killed")
        lane = lane if lane is not None else scan_replay._Lane(scan_replay.LANE_BASE)
        calls.append((window, dict(lane.open_until), config.INTRADAY_TREND_MODE, intraday_trend.EMA_SLOW))
        lane.alerts.append(_alert(window[0], len(lane.open_until)))
        lane.open_until[window[0]] = window[1]
        lane.confirmations.confirm_or_update("AAA|4w", window[0], 1)
        return lane
    return replay


@pytest.fixture
def env(tmp_path, monkeypatch):
    loads = []
    monkeypatch.setattr(mit, "CHECKPOINTS", tmp_path / "ckpt")
    monkeypatch.setattr(mit, "_code_fingerprint", lambda: "code-1")
    monkeypatch.setattr(mit, "_select", lambda until: None)
    monkeypatch.setattr(mit, "_symbols", lambda run: ["AAA", "SPY"])
    monkeypatch.setattr(mit, "load_frames", lambda tickers, years, *, until: (
        loads.append((tuple(tickers), tuple(years), until)), ({}, {}))[1])
    monkeypatch.setattr(config, "MARKET_REGIME_TICKER", "SPY")
    return tmp_path, loads


def test_build_runs_each_month_in_order_and_carries_the_lane(env, capsys):
    tmp_path, loads = env
    calls = []
    rows = mit.build(_run(), out_dir=tmp_path / "out", replay=_fake(calls))
    assert [c[0] for c in calls] == MONTHS
    assert calls[1][1] == {"2019-11-15": "2019-11-30"}                # the lane reached month 2
    assert [r["entry"] for r in rows] == [100.0, 101.0, 102.0, 103.0]
    assert {r["run"] for r in rows} == {_run().tag()} and {r["r_basis"] for r in rows} == {"net"}
    assert rows[0]["issued_at"] == "2019-11-15T10:30" and rows[0]["r_net"] == 0.9
    written = (tmp_path / "out" / "rows" / f"{_run().tag()}.jsonl").read_text(encoding="utf-8")
    assert [json.loads(line) for line in written.splitlines()] == rows
    assert not (tmp_path / "ckpt" / _run().tag()).exists()
    assert loads == [(("AAA", "SPY"), (2019,), "2023-12-31"), (("SPY",), (2018, 2019), "2023-12-31"),
                     (("AAA", "SPY"), (2020,), "2023-12-31"), (("SPY",), (2019, 2020), "2023-12-31")]
    assert "4/4 (100%) 2020-02: 1 rows" in capsys.readouterr().out


def test_a_crash_resumes_after_the_last_finished_month_with_its_lane(env, capsys):
    tmp_path, _ = env
    whole = mit.build(_run(), out_dir=tmp_path / "whole", replay=_fake([]))
    with pytest.raises(RuntimeError):
        mit.build(_run(), out_dir=tmp_path / "out", replay=_fake([], crash_at=2))
    capsys.readouterr()
    second = []
    rows = mit.build(_run(), out_dir=tmp_path / "out", replay=_fake(second))
    assert "resuming: 2/4 units restored" in capsys.readouterr().out
    assert [c[0] for c in second] == MONTHS[2:]
    assert second[0][1] == {"2019-11-15": "2019-11-30", "2019-12-01": "2019-12-31"}
    assert rows == whole


def test_checkpoints_from_other_code_are_replayed(env, monkeypatch):
    tmp_path, _ = env
    folder = tmp_path / "ckpt" / _run().tag()
    mit.save_unit(folder, mit.checkpoint_fingerprint(_run()), "2019-11", [{"stale": 1}], {})
    monkeypatch.setattr(mit, "_code_fingerprint", lambda: "code-2")
    calls = []
    rows = mit.build(_run(), out_dir=tmp_path / "out", replay=_fake(calls))
    assert len(calls) == 4 and {"stale": 1} not in rows


def test_a_month_after_a_gap_is_replayed_from_the_gap(env):
    tmp_path, _ = env
    folder, fp = tmp_path / "ckpt" / _run().tag(), mit.checkpoint_fingerprint(_run())
    state = scan_replay.lane_state(scan_replay._Lane("base", open_until={"X": "2019-11-30"}))
    mit.save_unit(folder, fp, "2019-11", [{"month": 11}], state)
    mit.save_unit(folder, fp, "2020-01", [{"month": 1}], {"name": "base", "confirmations": {}, "open_until": {}})
    calls = []
    rows = mit.build(_run(), out_dir=tmp_path / "out", replay=_fake(calls))
    assert [c[0] for c in calls] == MONTHS[1:]
    assert calls[0][1] == {"X": "2019-11-30"}
    assert rows[0] == {"month": 11} and {"month": 1} not in rows


def test_the_arm_and_the_neighbour_hold_for_the_whole_run(env):
    tmp_path, _ = env
    calls = []
    mit.build(_run(arm="short", reader=mit.NEIGHBOUR_READERS[1]), out_dir=tmp_path / "out",
              replay=_fake(calls))
    assert {(c[2], c[3]) for c in calls} == {("on", 26)}
    assert (config.INTRADAY_TREND_MODE, intraday_trend.EMA_SLOW) == ("off", 21)


# --- parity on the real hourly replay -----------------------------------------------------

REAL = ("2018-12-31", "2019-01-11")          # units 2018-12 and 2019-01 of the v74 fixture


def _tapes(frames):
    """26 RTH bars a session from each daily row in REAL: Open to Close, High/Low touched."""
    tapes = {}
    for symbol, frame in frames.items():
        parts = []
        for day, row in frame.loc[REAL[0]:REAL[1]].iterrows():
            closes = row["Open"] + (row["Close"] - row["Open"]) * np.arange(1, 27) / 26
            opens = np.concatenate([[row["Open"]], closes[:-1]])
            high, low = np.maximum(opens, closes), np.minimum(opens, closes)
            high[8], low[17] = max(high[8], row["High"]), min(low[17], row["Low"])
            parts.append(pd.DataFrame({"Open": opens, "High": high, "Low": low, "Close": closes,
                                       "Volume": float(row["Volume"]) / 26},
                                      index=pd.date_range(f"{day.date()} 09:30", periods=26, freq="15min")))
        if parts:
            tapes[symbol] = pd.concat(parts)
    return tapes


def _killed_after(limit):
    count = [0]

    def replay(*args):
        count[0] += 1
        if count[0] > limit:
            raise RuntimeError("killed")
        return mit._replay_unit(*args)
    return replay


@pytest.mark.slow
@pytest.mark.usefixtures("no_short_interest_queue")
def test_a_resumed_real_replay_equals_an_uninterrupted_one(sealed, tmp_path, monkeypatch, capsys):
    frames = _frames()
    tapes = _tapes(frames)
    monkeypatch.setattr(config, "MARKET_REGIME_TICKER", "SPY")
    monkeypatch.setattr(mit, "CHECKPOINTS", tmp_path / "ckpt")
    monkeypatch.setattr(mit, "HORIZONS", HORIZONS)
    monkeypatch.setattr(mit, "_select", lambda until: None)
    monkeypatch.setattr(mit, "_symbols", lambda run: sorted(frames))
    monkeypatch.setattr(mit, "load_frames", lambda tickers, years, *, until: (frames, tapes))
    run = mit.RunSpec("baseline", "base", REAL, tickers=BASE_TICKERS)
    whole = mit.build(run, out_dir=tmp_path / "whole")
    with pytest.raises(RuntimeError):
        mit.build(run, out_dir=tmp_path / "out", replay=_killed_after(1))
    saved = mit.load_units(tmp_path / "ckpt" / run.tag(), mit.checkpoint_fingerprint(run), ["2018-12"])
    assert set(saved["2018-12"]["lane"]) == {"name", "confirmations", "open_until"}
    capsys.readouterr()
    resumed = mit.build(run, out_dir=tmp_path / "out")
    assert "resuming: 1/2 units restored" in capsys.readouterr().out
    assert resumed == whole
    assert all(r["issued_at"] is not None and r["issued_at"][:10] >= REAL[0] for r in whole)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/backtest_scripts/test_measure_intraday_trend_checkpoint.py`
Expected: the V259B-12 tests pass; the new ones fail with `AttributeError: module 'measure_intraday_trend' has no attribute 'build'`.

- [ ] **Step 3: The build**

In `scripts/backtest/measure_intraday_trend.py`, add `import dataclasses` and `import shutil` to the standard-library imports, and to the swingbot imports:

```python
from swingbot import config  # noqa: E402
from swingbot.core.scanning import scan_replay  # noqa: E402
from swingbot.scan_params import ScanParams  # noqa: E402
```

Append at the end of the module:

```python
def _restored(names, done) -> list[str]:
    """The leading run of finished units; one after a gap is replayed (its lane would skip it)."""
    kept = []
    for name in names:
        if name not in done:
            break
        kept.append(name)
    return kept


def _unit_rows(lane, tag: str) -> list[dict]:
    """The unit's alerts as rows: the dict intraday_trend_stats.alert_row writes."""
    return [json.loads(json.dumps({**dataclasses.asdict(alert), "run": tag, "r_basis": "net"},
                                  default=_plain)) for alert in lane.alerts]


def _year_frames(symbols, year: int, until: str) -> tuple[dict, dict]:
    """The year's frames; SPY's 15-minute bars also carry the prior year (the reader's
    ten-session history at the start of January)."""
    daily, bars = load_frames(symbols, (year,), until=until)
    spy = config.MARKET_REGIME_TICKER
    _, spy_bars = load_frames([spy], (year - 1, year), until=until)
    if spy in spy_bars:
        bars[spy] = spy_bars[spy]
    return daily, bars


def _replay_unit(run: RunSpec, window, daily: dict, bars: dict, lane):
    """One month of one run through the real hourly replay, continuing `lane`."""
    base = tuple(run.tickers) if run.tickers is not None else tuple(universe())
    spec = scan_replay.ReplaySpec(base_tickers=base, horizons=tuple(HORIZONS), cadence="hourly",
                                  intraday_bars=bars)
    params = ScanParams.from_config()
    if run.lane == "base":
        return scan_replay.replay_base_scan(daily, window, params, spec=spec, lane=lane)
    return scan_replay.replay_extra_short_scan(daily, window, params, spec=spec,
                                               allowed_modes=EXTRA_MODES, lane=lane)


def _run_units(run, todo, done_count, total, units, lane, replay, fingerprint) -> None:
    """Replay the months still to do, persisting each with the lane state it ends on."""
    if not todo:
        return
    tag, until, folder = run.tag(), data_until(run.window), CHECKPOINTS / run.tag()
    _select(until)
    symbols, loaded, daily, bars = _symbols(run), None, {}, {}
    with arm_config(run.arm), reader_constants(run.reader):
        for i, name in enumerate(todo, start=done_count + 1):
            if int(name[:4]) != loaded:
                loaded = int(name[:4])
                daily, bars = _year_frames(symbols, loaded, until)
            lane = replay(run, _unit_window(name, run.window), daily, bars, lane)
            units[name] = _unit_rows(lane, tag)
            save_unit(folder, fingerprint, name, units[name], scan_replay.lane_state(lane))
            lane.alerts.clear()
            lane.excluded.clear()
            print(f"  [{tag}] {i}/{total} ({100 * i / total:.0f}%) {name}: "
                  f"{len(units[name])} rows", flush=True)


def _write_rows(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), encoding="utf-8")
    os.replace(tmp, path)


def build(run: RunSpec, *, out_dir, replay=None) -> list[dict]:
    """Every alert of one run, month by month. Each finished month is saved with the lane
    state that spans months; a restart restores both and replays only the rest. The rows
    land in <out_dir>/rows/<tag>.jsonl and the checkpoint directory is removed."""
    names, folder = unit_names(run.window), CHECKPOINTS / run.tag()
    fingerprint = checkpoint_fingerprint(run)
    done = load_units(folder, fingerprint, names)
    kept = _restored(names, done)
    units = {name: done[name]["rows"] for name in kept}
    lane = scan_replay.restore_lane(done[kept[-1]]["lane"]) if kept else None
    if kept:
        print(f"  [{run.tag()}] resuming: {len(kept)}/{len(names)} units restored", flush=True)
    _run_units(run, names[len(kept):], len(kept), len(names), units, lane,
               replay or _replay_unit, fingerprint)
    rows = [row for name in names for row in units[name]]
    _write_rows(Path(out_dir) / "rows" / f"{run.tag()}.jsonl", rows)
    shutil.rmtree(folder, ignore_errors=True)
    return rows
```

- [ ] **Step 4: Run the tests to verify they pass, with the neighbours**

Run: `python scripts/dev/testrun.py file tests/backtest_scripts/test_measure_intraday_trend_checkpoint.py`
Expected: all pass, `0 failed` (the real-replay parity test is `slow`; a single-file run includes it).

Then: `python scripts/dev/testrun.py file tests/backtest_scripts/test_measure_intraday_trend.py`.
Expected: `0 failed`, unchanged.

- [ ] **Step 5: Complexity and syntax**

Run: `python scripts/dev/complexity_gate.py` and `python -m py_compile scripts/backtest/measure_intraday_trend.py`
Expected: the gate passes (`_run_units` 4, `build` 3, `_restored` 3); no syntax error.

- [ ] **Step 6: Commit**

```bash
git add scripts/backtest/measure_intraday_trend.py tests/backtest_scripts/test_measure_intraday_trend_checkpoint.py
git commit -m "feat(v259): month-by-month producer build with lane-carrying resume and real-replay parity (V259B-12b)"
```

