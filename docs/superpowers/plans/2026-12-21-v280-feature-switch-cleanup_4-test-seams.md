# v280 — Feature-switch cleanup — Part 4: test seams

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-21-v280-feature-switch-cleanup-design.md](../specs/2026-12-21-v280-feature-switch-cleanup-design.md)
**Index:** [2026-12-21-v280-feature-switch-cleanup_0-index.md](2026-12-21-v280-feature-switch-cleanup_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope of this part: the suite stops depending on the old value of four switches, so that parts 5 to 7 can delete them.
Today 24 test files switch the manager's clock off, 23 use the plan engine's off or shadow mode, and the whole suite
runs without the pre-post rebuild and without the analysis cache. V280-15 gives the manager one place that reads the
clock, and tests patch that. V280-16 moves tests to the live plan engine. V280-17 and V280-18 switch the rebuild and
the cache on for every test. Only V280-15 changes a line under `swingbot/`; it changes no behaviour.

Order: V280-15 → V280-16 → V280-17 → V280-18, one at a time (`tests/helpers.py`, `tests/conftest.py` and several test
files are shared). V280-15 needs V280-11b, V280-17 needs V280-9b and V280-12.

Rules for every task here:

- **A sweep keeps what each test proves.** A test that only passes because its subject went quiet is a failed task:
  no `assert items` or similar guard is loosened, no expected value changes unless the task names it.
- **Tests of a switch's old value stay on that value** and go with the switch. Each task lists them; nobody converts
  or deletes them here.
- **File lists were taken on 2026-12-29.** Each task repeats the `git grep` first. A file that is not on the list gets
  the same rule and is named in the task report.
- **Database.** Many of these files use `tests/conftest.py`'s test database in the shared `swing-db` container. Run
  `/replicate-prod-db` once per session before the first run, run one pytest process at a time per checkout, and never
  create another container. Never print a database URL.
- **Scripts marked "throwaway"** are saved in the session's scratch directory, run from the checkout root, and never
  committed.

# Phase 9 — Clock and plan-engine seams

### Task V280-15: Manager clock seam: `_tick_session`

**Model:** opus — touches when the live manager steps plans, which is money; the edit must be exactly behaviour-preserving.

**Files:**
- Modify: `swingbot/core/planning/plan_manager.py` (`PlanManager.poll`; new function after `_poll_window`)
- Modify: `scripts/dev/complexity_baseline.json` (`--update`: `PlanManager.poll` 17 → 15)
- Modify: `tests/helpers.py`
- Create: `tests/planning/test_tick_session.py`
- Modify: the 20 test files of Step 6

**Interfaces:**
- Consumes (V280-11b): `tests/planning/test_parity_manager_session.py` and its golden, run unedited.
- Produces:
  - `plan_manager._tick_session(now=None) -> bool | None` — None: the manager sleeps; else whether `now` counts as the
    regular session. The only reader of `config.INTRADAY_RTH_ONLY` in `swingbot/core/planning/`.
  - `tests.helpers.always_open_manager(monkeypatch) -> None` — patches `_tick_session` to answer True.
- V280-20 deletes the first two lines of `_tick_session`, the four tests under "Left on the switch" below, and the
  `INTRADAY_RTH_ONLY` rows of `test_tick_session.py`.

`poll()` reads the switch twice: once to decide whether it sleeps, once to decide whether the hour is regular. Both
move into one function with the same order of calls. With the switch off the answer was "never sleeps, always
regular", so a test that switched the clock off can patch the function to True and mean the same thing.

- [ ] **Step 1: Write the failing test**

Create `tests/planning/test_tick_session.py`:

```python
"""v280: `plan_manager._tick_session`, the manager's one reading of the clock.

`_before_v280` is poll()'s two conditions as they stood before the seam. The grid
walks every half hour of ten days, so each session boundary, both weekends' edges
and the two switch values are compared, under both session models."""
import datetime as dt
import inspect

import pytest

from swingbot import config
from swingbot.core.market.session import US_MARKET_TZ
from swingbot.core.planning import plan_manager as pm
from tests.helpers import always_open_manager
from tests.planning.test_plan_manager_live_gate import _stepped

FRIDAY = dt.datetime(2026, 8, 28, tzinfo=US_MARKET_TZ)
GRID = [FRIDAY + dt.timedelta(minutes=30 * step) for step in range(10 * 48)]
QUIET = dt.datetime(2026, 8, 27, 0, 30, tzinfo=US_MARKET_TZ)     # 06:30 Berlin
RTH = dt.datetime(2026, 8, 27, 12, 0, tzinfo=US_MARKET_TZ)
AFTER = dt.datetime(2026, 8, 27, 16, 30, tzinfo=US_MARKET_TZ)


def _before_v280(now):
    if config.INTRADAY_RTH_ONLY and not pm._poll_window(now):
        return None
    return pm.is_regular_session(now) if config.INTRADAY_RTH_ONLY else True


@pytest.fixture(autouse=True)
def _pins(monkeypatch):
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)
    monkeypatch.setattr(config, "QUIET_HOURS_START_BERLIN", 23)
    monkeypatch.setattr(config, "QUIET_HOURS_END_BERLIN", 8)
    monkeypatch.setattr(config, "PYRAMIDING_ENABLED", False)


@pytest.mark.invariant
@pytest.mark.parametrize("model", ["23x5", "rth"])
@pytest.mark.parametrize("gated, readings", [(True, {None, False, True}), (False, {True})])
def test_every_half_hour_reads_as_before(monkeypatch, model, gated, readings):
    monkeypatch.setattr(config, "SESSION_MODEL", model)
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", gated)
    got = [pm._tick_session(now) for now in GRID]
    assert got == [_before_v280(now) for now in GRID]
    assert set(got) == readings          # the grid reaches every answer


def test_without_a_clock_it_reads_the_wall_clock(monkeypatch):
    """run_manager_tick() polls with now=None; both checks must see that None."""
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    seen = []
    monkeypatch.setattr(pm, "is_quiet_hours", lambda now: seen.append(("quiet", now)))
    monkeypatch.setattr(pm, "is_regular_session", lambda now: seen.append(("regular", now)) or True)
    assert pm._tick_session() is True
    assert seen == [("quiet", None), ("regular", None)]


@pytest.mark.parametrize("reading, stepped", [(None, False), (False, True), (True, True)])
def test_poll_sleeps_only_on_none(monkeypatch, reading, stepped):
    monkeypatch.setattr(pm, "_tick_session", lambda now=None: reading)
    assert _stepped(monkeypatch, RTH) is stepped


@pytest.mark.parametrize("now, regular", [(RTH, True), (AFTER, False)])
def test_poll_hands_the_reading_to_the_feed(monkeypatch, now, regular):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    seen = []
    monkeypatch.setattr(pm.PlanManager, "_feed_bookkeeping",
                        lambda self, plan, events, reading, when: seen.append(reading) or [])
    assert _stepped(monkeypatch, now)
    assert seen == [regular]


def test_the_seam_is_the_only_reader_of_the_switch():
    assert inspect.getsource(pm).count("config.INTRADAY_RTH_ONLY") == 1
    assert "config.INTRADAY_RTH_ONLY" in inspect.getsource(pm._tick_session)


def test_the_helper_opens_a_dark_hour(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    assert not _stepped(monkeypatch, QUIET)
    always_open_manager(monkeypatch)
    assert _stepped(monkeypatch, QUIET)
```

- [ ] **Step 2: Run it; it must fail**

```bash
python scripts/dev/testrun.py file tests/planning/test_tick_session.py
```

Expected: `ImportError: cannot import name 'always_open_manager' from 'tests.helpers'`.

- [ ] **Step 3: Add the seam**

`swingbot/core/planning/plan_manager.py`, between `_poll_window` and `ext_phase`:

```python
def _tick_session(now=None) -> bool | None:
    """The manager's one reading of the clock for a poll: None = it sleeps, else
    whether `now` counts as the regular session.

    INTRADAY_RTH_ONLY=false is the documented pre-v64 escape hatch: it never
    sleeps and draws no regular-hours distinction, so every hour is regular."""
    if not config.INTRADAY_RTH_ONLY:
        return True
    if not _poll_window(now):
        return None
    return is_regular_session(now)
```

In `PlanManager.poll`, replace everything from the comment line `# INTRADAY_RTH_ONLY=false is still the documented
pre-v64 escape` down to and including `regular = is_regular_session(now) if config.INTRADAY_RTH_ONLY else True` with:

```python
        # `regular` is true NYSE RTH, not the wider tape window: a resting broker
        # stop order only fires during regular hours, so the feed's session label
        # and stop-move notices key off it, not off whether _step() ran (v81).
        regular = _tick_session(now)
        if regular is None:
            return []
```

The line before stays (`# window is a live tape print. See ...`, then `#`), and so does the line after
(`events: list[PlanEvent] = self.resend_notices(now)`). `None` and `False` mean different things here: never write
`if not regular`. The docstrings of `_arms_near_stop` and `_poll_window` stay as they are until V280-20.

- [ ] **Step 4: Add the helper**

Append to `tests/helpers.py`:

```python
def always_open_manager(monkeypatch) -> None:
    """The plan manager steps every plan on every poll and calls the hour regular.

    For tests about what a poll does, not about when it runs: the wall clock then
    never decides the result. A test of the clock itself uses the real
    ``plan_manager._tick_session`` with an explicit ``now``."""
    from swingbot.core.planning import plan_manager

    monkeypatch.setattr(plan_manager, "_tick_session", lambda now=None: True)
```

- [ ] **Step 5: Prove the seam before touching another test**

```bash
python scripts/dev/testrun.py file tests/planning/test_tick_session.py
python scripts/dev/testrun.py file tests/planning/test_parity_manager_session.py
python scripts/dev/testrun.py file tests/planning/test_plan_manager_poll_window.py
python scripts/dev/testrun.py file tests/planning/test_plan_manager_live_gate.py
git status --short tests/planning/golden
```

Expected: `0 failed` four times, and no line from the last command. The first file compares every half hour of ten days
under both session models and both switch values with the old two conditions.

- [ ] **Step 6: Move the tests off the switch**

```bash
git grep -nE "INTRADAY_RTH_ONLY['\"], False" -- tests
```

24 files on 2026-12-29. **Left on the switch** (they test the switch; V280-20 deletes them):

| File | Test |
|---|---|
| `tests/planning/test_plan_manager_poll_window.py` | `test_rth_only_off_still_runs_the_full_machine_round_the_clock` (also named in `tests/.audit-keep.toml`) |
| `tests/planning/test_plan_manager_live_gate.py` | `test_rth_only_off_steps_through_the_pause` |
| `tests/planning/test_plan_manager_session.py` | `test_flag_off_restores_round_the_clock_behaviour` |
| `tests/planning/test_near_stop_event.py` | `test_extended_hours_stay_unarmed_without_the_rth_gate` |

**Swept**, 21 pins in 20 files, by the throwaway script below:
`tests/planning/`: `test_confluence_stop_clamp.py`, `test_manager_singleton_staleness_repro.py`,
`test_plan_manager_active.py`, `test_plan_manager_atomic_writes.py`, `test_plan_manager_atr_band.py`,
`test_plan_manager_concurrent_close.py`, `test_plan_manager_confluence_ceiling.py`, `test_plan_manager_exit_retry.py`,
`test_plan_manager_limit_entry.py`, `test_plan_manager_logging.py` (two pins), `test_plan_manager_net_labels.py`,
`test_plan_manager_partial.py`, `test_plan_manager_pending.py`, `test_plan_manager_quote_guard.py`,
`test_plan_manager_stop_ceiling.py`, `test_poll_demand.py`, `test_risk_cap_entry_recorded.py`,
`test_trade_monitor_wiring.py`; `tests/scanning/test_feed_close_routes.py`; `tests/tracking/test_tradelog_v2.py`.

The rule: the pin becomes `always_open_manager(monkeypatch)`; every other pin beside it stays, `SESSION_MODEL` above all
(it still decides which legs act outside regular hours). Save as `sweep15.py`:

```python
"""V280-15, throwaway: the clock pin becomes the seam. Run from the checkout root."""
import pathlib
import re
import subprocess

LEFT = {"test_plan_manager_poll_window.py", "test_plan_manager_live_gate.py",
        "test_plan_manager_session.py", "test_near_stop_event.py"}
PIN = re.compile(r"monkeypatch\.setattr\(config, (['\"])INTRADAY_RTH_ONLY\1, False\)")
OLD, NEW = "from tests.helpers import make_ohlcv\n", "from tests.helpers import always_open_manager"


def with_import(text: str) -> str:
    if OLD in text:
        return text.replace(OLD, f"{NEW}, make_ohlcv\n", 1)
    lines = text.split("\n")
    imports = [i for i, line in enumerate(lines) if re.match(r"(from|import) ", line)]
    ours = [i for i in imports if lines[i].startswith("from tests.")]
    at = next((i for i in ours if lines[i] > NEW), (ours or imports)[-1] + 1)
    return "\n".join([*lines[:at], NEW, *lines[at:]])


hits = subprocess.run(["git", "grep", "-lE", r"INTRADAY_RTH_ONLY['\"], False", "--", "tests"],
                      capture_output=True, text=True, check=True).stdout.split()
for path in (pathlib.Path(hit) for hit in hits):
    if path.name in LEFT:
        continue
    text, count = PIN.subn("always_open_manager(monkeypatch)", path.read_text(encoding="utf-8"))
    path.write_text(with_import(text), encoding="utf-8", newline="\n")
    print(count, path)
```

Then by hand:

1. **Now unused imports.** Delete the line `    from swingbot import config` inside the swept fixture of
   `test_plan_manager_pending.py`, `test_trade_monitor_wiring.py` and `test_tradelog_v2.py` (the module-level import
   stays), and the module-level `from swingbot import config` of `test_plan_manager_concurrent_close.py`,
   `test_plan_manager_confluence_ceiling.py` and `test_plan_manager_logging.py`.
2. **Three tests need the real clock.** `test_quiet_hours_clear_the_previous_demand` (`test_poll_demand.py`),
   `test_run_manager_tick_is_a_no_op_during_quiet_hours` and `test_run_manager_tick_is_a_no_op_outside_the_live_phases`
   (`test_trade_monitor_wiring.py`) switch the clock back on inside a file whose autouse fixture switches it off. In
   both files add below the imports (in `test_trade_monitor_wiring.py`: below `pytestmark`):

```python
#: The real clock reading, for the tests that the always-open fixture must not decide.
_REAL_TICK_SESSION = pm._tick_session
```

   and in each of the three tests, directly after `monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)`:

```python
    monkeypatch.setattr(pm, "_tick_session", _REAL_TICK_SESSION)
```

- [ ] **Step 7: Run what moved**

```bash
git grep -nE "INTRADAY_RTH_ONLY['\"], False" -- tests
python -m pytest -q $(git diff --name-only -- tests | grep "/test_") tests/planning/test_tick_session.py tests/planning/test_plan_manager_session.py tests/planning/test_near_stop_event.py
python scripts/dev/testrun.py file tests/dev/test_suites.py
python scripts/dev/complexity_gate.py --update
python scripts/dev/complexity_gate.py
```

Expected: the first command prints one line for each of the four tests in the table. Pytest: `0 failed`, no skip that
names the test database, about 3 minutes. The gate locks in `PlanManager.poll 17 -> 15`, then passes.

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/planning/plan_manager.py scripts/dev/complexity_baseline.json tests/helpers.py tests/planning tests/scanning/test_feed_close_routes.py tests/tracking/test_tradelog_v2.py
git status --short
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): the plan manager reads the clock in one place, tests patch that place (V280-15)"
```

### Task V280-16: Tests stop using `PLAN_ENGINE_V2` off and shadow

**Model:** sonnet — a wide but mechanical test sweep with an exact rule per file.

**Files:**
- Modify: `tests/helpers.py`
- Modify: the 17 test files of the two tables below

**Interfaces:**
- Consumes (V280-15): `tests/helpers.py` already carries `always_open_manager`.
- Produces: `tests.helpers.no_v2_plan(monkeypatch) -> None` — engine on, `analyze.attach_plan_v2` leaves
  `item.plan_v2` at None and stamps no rejection.
- V280-28 deletes the tests and test cases under "Left for V280-28".

Three ideas cover every pin. **Shadow** was used to get a plan built without dropping items: the live engine builds the
same plan, so the pin becomes `"on"`. **Off around a scan** meant "this test is not about the plan": that is
`no_v2_plan`. **Off around an embed** meant "show the scenario's own numbers": the live engine shows them when the item
has no v2 plan (after a failed build), so the item loses its plan instead. No expected value changes in any of them.

**Left for V280-28**, because the old mode is what they prove. Do not touch them:

| File | Test |
|---|---|
| `tests/scanning/test_engine_v2_plans.py` | `test_flag_off_attaches_nothing` |
| `tests/scanning/test_engine_v2_plans.py` | `test_shadow_mode_keeps_the_legacy_alert_when_v2_rejects` |
| `tests/scanning/test_simple_alerts.py` | `test_simple_alert_prices_follow_the_same_cutover_as_the_full_embed` (its live half is `test_v2_ticket_quotes_the_plans_own_levels`) |
| `tests/scanning/test_outlook_run.py` | `test_the_v2_engine_must_be_on` |
| `tests/scanning/test_v267_issue_rejection.py` | `test_the_gate_is_off_unless_the_v2_engine_is_on` |
| `tests/planning/test_rebuild.py` | `test_legacy_mode_keeps_and_stamps_the_scenario` |
| `tests/scanning/test_cutover.py` | `test_flag_shadow_display_numbers_stay_legacy` |
| `tests/regime/test_regime_embeds.py` | only the `"shadow"` case of `test_the_simple_alert_ends_with_the_line_on_both_branches` and `test_without_a_line_every_builder_is_byte_identical_to_pre_v239` |
| `tests/scanning/test_intraday_alert_lines.py` | only the `"shadow"` case of `test_the_simple_alert_ends_with_the_field_on_both_branches` and `test_without_a_stamp_every_builder_is_byte_identical_to_pre_v259` |

The last two rows show the legacy simple mirror carrying a line that is read from a v2 plan. With the engine on, an item
without a v2 plan has no such line and an item with one gets the ticket, so those cases have no live counterpart.

`tests/admin/test_guide_switches.py` and `tests/test_config_fvg_mode.py` name the modes as settings text; they are out
of this task.

- [ ] **Step 1: List the pins**

```bash
git grep -nE "PLAN_ENGINE_V2['\"], (['\"](off|shadow)|flag|engine)" -- tests
```

Every hit is in the table above, in Step 3 or Step 4, or in the two files named out of scope. A new one gets the rule
that fits its idea.

- [ ] **Step 2: Write the helper's test, then the helper**

In `tests/scanning/test_engine_v2_plans.py` change the import to `from tests.helpers import make_ohlcv, no_v2_plan` and
add, directly before `test_illiquid_ticker_skips_new_signals_but_still_monitors_open_trades`:

```python
def test_no_v2_plan_lets_every_item_through_without_a_plan(monkeypatch, tmp_path, stub_batch_fetch):
    """The seam of tests/helpers.py: like a failed build, never like a rejection."""
    no_v2_plan(monkeypatch)
    _setup_minimal_scan(monkeypatch, tmp_path)
    captured = []
    monkeypatch.setattr(dedup, "dedup_scan_items", lambda items: captured.extend(items) or [])
    engine._sync_run_scan("4w", require_confirmation=False, progress=None, min_confluence=0)
    assert captured, "fixture must produce at least one real scenario"
    assert all(item.plan_v2 is None and item.plan_v2_rejected is None for item in captured)
```

Run: `python scripts/dev/testrun.py file tests/scanning/test_engine_v2_plans.py`
Expected: `ImportError: cannot import name 'no_v2_plan'`.

Append to `tests/helpers.py`:

```python
def no_v2_plan(monkeypatch) -> None:
    """A scan whose items reach the alert path without a v2 plan, as after a failed build.

    For tests about something other than the plan: scoring, dedup, fetch, telemetry.
    The engine stays on; ``item.plan_v2`` keeps its default None and no rejection
    is stamped, so nothing drops the item."""
    from swingbot import config
    from swingbot.core.scanning import analyze

    monkeypatch.setattr(config, "PLAN_ENGINE_V2", "on")
    monkeypatch.setattr(analyze, "attach_plan_v2", lambda item, *args, **kwargs: None)
```

Run the file again. Expected: `0 failed`.

- [ ] **Step 3: Value-only pins**

Replace `"PLAN_ENGINE_V2", "shadow"` (or `"off"` where the table says so) with `"PLAN_ENGINE_V2", "on"`, nothing else:

| File | Pins | Note |
|---|---|---|
| `tests/scanning/test_engine_v2_plans.py` | 13 shadow | every shadow pin except the test left above; also Step 4's rename |
| `tests/scanning/test_decision_debug_logs.py` | 2 shadow | |
| `tests/scanning/test_gate_rejection_hooks.py` | 1 shadow | |
| `tests/scanning/test_mtf_gate.py` | 1 shadow | `mp.setattr` in `_scan_with_funnel`; two analysis-cache test files import it |
| `tests/scanning/test_rs_gate_wiring.py` | 1 shadow | `mp.setattr` in `_scan_with_funnel` |
| `tests/scanning/test_short_funnel.py` | 2 shadow | one is a tuple row in `_base_alert_scan` |
| `tests/scanning/test_stale_frame_guard.py` | 1 shadow | |
| `tests/scanning/test_trigger_distance_price.py` | 1 shadow | |
| `tests/tracking/test_log_trade_confidence_points.py` | 1 shadow | |
| `tests/scanning/test_embed_quote_line.py` | 1 off | its item has no v2 plan already |
| `tests/scanning/test_simple_alerts.py` | 3 off | `test_simple_alert_renders_every_required_field`, `test_simple_alert_omits_tp2_when_there_is_no_second_target`, `test_legacy_simple_mirror_is_a_new_setup_push`: the items have no v2 plan. The parametrized cutover test stays |

- [ ] **Step 4: Pins that need more than the value**

`tests/scanning/test_engine_v2_plans.py`: rename `test_flag_shadow_attaches_plan_without_touching_legacy` to
`test_attach_builds_the_plan_and_leaves_the_scenario_alone` (its name also stands in a comment of
`test_quality_scoring_actually_runs_and_produces_a_nonzero_score`), and in its own comment write "about what attaching
touches" for "about shadow-mode side effects".

`tests/scanning/test_engine_quality_inputs.py`, `test_score_confidence_receives_rs_breadth`: the pin becomes
`no_v2_plan(monkeypatch)`; import `make_ohlcv, no_v2_plan`.

`tests/scanning/test_short_lane_scan.py`: in `merge_env` the pin and the `attach_plan_v2` patch below it become the one
line `no_v2_plan(monkeypatch)`; add `from tests.helpers import no_v2_plan` below the `short_candidates` import at the
top; in `test_rejected_plan_drops_the_item` drop the now redundant `PLAN_ENGINE_V2` line.

`tests/presentation/test_feed_headline.py`:

```python
def test_the_simple_alert_carries_the_entry_it_prints(_alerts_env):
    # Without a v2 plan the simple alert prints "Entry **x.xx**"; with one it is the ticket.
    item = make_item()
    embed = ae.build_simple_alert(item)
```

(the three assertions stay).

`tests/scanning/test_build_alert_checks.py`: remove the now unused `import swingbot.config as config`, and

```python
def test_without_a_live_plan_the_sink_is_not_used(alert_env, seen):
    item = make_item(analysed_at=1000.0)
    item.plan_v2 = None
    sink = SinkFake(alert_env.trace)
    ap = make_pass(alert_env.tlog(), sink=sink)
    assert scan_run._build_alert(item, ap, None) == "alerted"
```

(the assertions below stay).

`tests/scanning/test_short_alert_parity.py`:

```python
def test_the_legacy_simple_form_carries_it_too():
    item = _short_item()
    item.plan_v2 = None
    text = _embed_text(build_simple_alert(item))
    assert "CHECK BORROW AVAILABILITY" in text and "isolated" in text.lower()
```

`tests/scanning/test_embeds_v3.py`, `test_an_unclamped_stop_renders_as_before`: the loop header becomes the two lines
below, and the `setattr` inside the loop goes:

```python
    monkeypatch.setattr(config, "PLAN_ENGINE_V2", "on")
    for plan_v2 in (None, make_plan_v2()):
```

and the last test of the file:

```python
@pytest.mark.parametrize("with_plan", [False, True])
def test_the_full_embed_carries_the_entry_its_simple_embed_speaks(monkeypatch, with_plan):
    """v273 level check: build_embed sets the entry_price extra the simple builders set."""
    monkeypatch.setattr(config, "PLAN_ENGINE_V2", "on")
    item = make_item(plan_v2=make_plan_v2() if with_plan else None)
```

- [ ] **Step 5: Run what moved, and what imports it**

```bash
git grep -nE "PLAN_ENGINE_V2['\"], ['\"](off|shadow)" -- tests
python -m pytest -q $(git diff --name-only -- tests | grep "/test_") tests/analysis_cache tests/scanning/test_short_lane_admission.py tests/scanning/test_build_alert_simple_first.py
```

Expected: the first command prints exactly six lines, one for each test left except the parametrized one (its value is
a parameter), plus the two rows of `tests/admin/test_guide_switches.py`. Pytest: `0 failed`. A test that now finds no
item met a gate that shadow mode ignored (`qualify`, the issue-time heat gate): name it in the report and give the
fixture what the live gate asks for; never loosen the assertion.

- [ ] **Step 6: Commit**

```bash
git add tests/helpers.py tests/presentation/test_feed_headline.py tests/tracking/test_log_trade_confidence_points.py tests/scanning
git status --short
git -c user.email=caominhgiahuy@gmail.com commit -m "test(v280): tests run the live plan engine; no_v2_plan replaces the off mode (V280-16)"
```

# Phase 10 — Rebuild and analysis-cache seams

### Task V280-17: Rebuild seam: tests run with the rebuild on

**Model:** sonnet — one fixture and one marker, with the exact list of files that need the real path.

**Files:**
- Modify: `tests/conftest.py` (`_pin_dotenv_settings`; new fixture before `_repin_dotenv_settings`), `pytest.ini`
- Create: `tests/scanning/test_requote_seam.py`
- Modify (marker): the eleven files of Step 4
- Modify: `tests/scanning/test_kill_split.py`

**Interfaces:**
- Consumes (V280-7): conftest's G3 pins. Consumes (V280-9b, V280-10, V280-12): their test files, which get the marker
  line and nothing else; both goldens stay byte-identical.
- Produces: `PLAN_REBUILD_ENABLED` pinned True for the suite; autouse fixture `_no_requote`, which patches
  `requote._wants_quote` to answer False; marker `real_requote` that opts a test out.
- V280-23 drops the pin, the four flag-off tests listed below and `_scan_env`'s `rebuild_on` parameter. The fixture and
  the marker stay.

With the switch off, `iter_fresh` yields the items untouched. With it on and no item asking for a quote, `iter_fresh`
yields them untouched too, so a scan test posts the same plans on either value and never reaches a provider. What
differs is bookkeeping: `requote.enabled` is True and scan telemetry carries a `rebuild` block of zeros. The prototype
run of 2026-12-29 (scanning, regime, commands, analysis cache, market data and tracking suites) found no test that
minds, apart from the files that test the re-quote.

**Left on the old value** until V280-23: `test_flag_off_yields_everything_untouched_with_no_fetch` (`test_requote.py`),
`test_flag_off_still_fetches_nothing` (`test_requote_stale.py`), `test_flag_off_scan_is_todays_path`
(`test_scan_rebuild_wiring.py`), `test_build_alerts_flag_off_is_todays_loop` (`test_short_lane_rebuild.py`).

- [ ] **Step 1: Write the failing test**

Create `tests/scanning/test_requote_seam.py`:

```python
"""v280: tests/conftest.py's `_no_requote`: the rebuild is on, nothing is quoted."""
import pytest

from swingbot import config
from swingbot.core.scanning.requote import Requote
from tests.scanning.test_requote import NOW, Clock, Quotes, _item, _keep


def _post(items):
    quotes, seen = Quotes(), []
    rq = Requote(items, quote_fn=quotes, clock=Clock(), now_fn=lambda: NOW)
    return rq, list(rq.iter_fresh(items, rebuild=_keep(seen))), quotes.calls, seen


def test_by_default_every_item_passes_through_unquoted():
    items = [_item("AAPL"), _item("MSFT", ok=False), _item("NVDA")]
    rq, posted, calls, rebuilt = _post(items)
    assert config.PLAN_REBUILD_ENABLED is True and rq.enabled
    assert posted == items and calls == [] and rebuilt == []
    assert rq.age_at_persist("AAPL") is None and rq.price_for("AAPL") is None
    assert set(rq.stats().values()) == {0}


@pytest.mark.real_requote
def test_the_marker_brings_the_real_requote_back():
    items = [_item("AAPL"), _item("MSFT", ok=False)]
    _rq, posted, calls, rebuilt = _post(items)
    assert posted == items and calls == [["AAPL"]] and [t for t, _ in rebuilt] == ["AAPL"]
```

Run: `python scripts/dev/testrun.py file tests/scanning/test_requote_seam.py`
Expected: both tests fail (`PLAN_REBUILD_ENABLED is True` is False; the marked one quotes nothing).

- [ ] **Step 2: Register the marker**

`pytest.ini`, directly after the `real_engine:` line:

```ini
    real_requote: runs the pre-post re-quote and rebuild with the test's own quotes; opts out of the autouse `_no_requote`
```

- [ ] **Step 3: Pin the switch on and add the fixture**

`tests/conftest.py`, in `_pin_dotenv_settings`: V280-7's first loop becomes

```python
    for attr in ("DAILY_DELTA_FETCH", "TAPE_SHARED_ENABLED"):
        monkeypatch.setattr(config, attr, False)
    # The pre-post rebuild runs as in production; `_no_requote` below keeps it off the network.
    monkeypatch.setattr(config, "PLAN_REBUILD_ENABLED", True)
```

(in the comment above that loop "these seven" becomes "these"), and directly before the fixture
`_repin_dotenv_settings`:

```python
@pytest.fixture(autouse=True)
def _no_requote(request, monkeypatch):
    """v280: the pre-post rebuild is on for every test, but no item asks for a quote,
    so a scan posts the plans it built and fetches nothing. The module is imported
    here on purpose: one first loaded inside a test would miss the patch. Tests of
    the re-quote itself carry ``@pytest.mark.real_requote`` and fake the quotes."""
    if request.node.get_closest_marker("real_requote"):
        return
    from swingbot.core.scanning import requote
    monkeypatch.setattr(requote, "_wants_quote", lambda item: False)
```

The import costs about 0.2 s once per test process and loads neither matplotlib nor discord.

- [ ] **Step 4: Mark the files that run the real re-quote**

A file needs the marker when it iterates a real `Requote`, or runs a scan with `_scan_env(..., rebuild_on=True)`, the
`early` fixture or `parity_scan`. Find them, then compare with the table:

```bash
git grep -lE "Requote\(|rebuild_on=True|import .*\bearly\b|run_parity_scan|parity_scan\.arm|_default_quote_fn" -- tests
```

| Files in `tests/scanning/` | Change |
|---|---|
| `test_requote.py`, `test_requote_per_ticker.py`, `test_requote_stale.py`, `test_short_lane_rebuild.py`, `test_stale_label_after_refetch.py`, `test_no_plan_fallback.py`, `test_plan_engine_parity.py`, `test_posting_parity.py` | below the last import: a blank line, then `pytestmark = pytest.mark.real_requote`. `test_requote_per_ticker.py` also needs `import pytest` |
| `test_scan_rebuild_wiring.py`, `test_early_post_scan.py`, `test_early_post_scenarios.py` | the existing line becomes `pytestmark = [pytest.mark.usefixtures("no_short_interest_queue"), pytest.mark.real_requote]` |

The marker goes on the file that holds the tests: it does not travel with an imported fixture (`on`, `early`,
`_scan_env`). `tests/scanning/parity_scan.py` (no tests) and `tests/commands/test_stream_tape_parity.py` (no scan) get
none. Most tests of the two early-post files pass without it, but quietly without a rebuild: mark the whole file.

`tests/scanning/test_kill_split.py`, `test_the_scan_engages_from_the_split_inputs`: `rebuild_on=False` becomes
`rebuild_on=True`. The test is about the kill switch; without the marker nothing is quoted.

- [ ] **Step 5: Run the re-quote files, both goldens and a wide sample**

```bash
python scripts/dev/testrun.py file tests/scanning/test_requote_seam.py
python -m pytest -q $(git grep -l real_requote -- tests | grep "/test_") tests/scanning/test_kill_split.py
python scripts/dev/testrun.py suite scanning
python scripts/dev/testrun.py suite scanning-short-shock
python scripts/dev/testrun.py suite scanning-intraday
python scripts/dev/testrun.py suite discord
python scripts/dev/testrun.py file tests/dev/test_suites.py
git status --short tests/scanning/golden
```

Expected: `0 failed` each time, no golden listed. A failure in a file outside the table means its scan now
quotes, or counts a `rebuild` block: if it iterates the re-quote, it is a missing row of the table; otherwise give the
assertion the live value and name the file in the report.

- [ ] **Step 6: Commit**

```bash
git add pytest.ini tests/conftest.py tests/scanning
git status --short
git -c user.email=caominhgiahuy@gmail.com commit -m "test(v280): the suite runs with the pre-post rebuild on; real_requote opts in to real re-quotes (V280-17)"
```

### Task V280-18: Analysis-cache seam: tests run with the cache on

**Model:** sonnet — one pin and one small fixture; the risk is order dependence between tests, which a test covers.

**Files:**
- Modify: `tests/conftest.py` (`_pin_dotenv_settings`; new fixture before `_repin_dotenv_settings`)
- Modify: `tests/analysis_cache/test_analysis_cache_wiring.py`

**Interfaces:**
- Consumes (V280-17): conftest as it left it.
- Produces: `ANALYSIS_CACHE` pinned `"on"` for the suite; autouse fixture `_fresh_structure_cache`, which clears
  `structure.STRUCTURE_CACHE` before each test when that module is loaded.
- V280-24 drops the pin and the off cases listed below; the fixture stays.

The cache is one object per process and its key is the ticker plus a fingerprint of the frame, so a hit gives the same
levels as a build (`test_cache_on_matches_the_golden_cold_and_warm`). Its hit and miss counts do depend on what ran
before, and so would a test that breaks a builder on purpose. Emptying the cache before each test removes both.

**Left on the old value** until V280-24, because the off mode is what they prove: `test_scan_rows_without_a_cache`
(`tests/analysis_cache/test_analysis_cache_telemetry.py`; the file needs no edit here), the `"off"` and `"shadow"` cases
of `test_analysis_cache_follows_the_mode`, and the `"off"` cases of `test_scan_ticker_passes_the_cache_and_the_scan_clock`
and `test_base_lane_passes_the_cache_and_one_now` (`test_analysis_cache_wiring.py`).

- [ ] **Step 1: Write the failing test**

`tests/analysis_cache/test_analysis_cache_wiring.py`, directly before
`test_extra_lane_passes_its_context_cache_and_no_now`:

```python
@pytest.mark.parametrize("run", [1, 2])
def test_a_scan_fills_the_live_cache_and_every_test_starts_cold(run, data_dir):
    """tests/conftest.py: ANALYSIS_CACHE is pinned on and `_fresh_structure_cache`
    empties the process-wide cache, so the second run is as cold as the first."""
    assert config.ANALYSIS_CACHE == "on"
    assert structure.STRUCTURE_CACHE.stats()["cache_entries"] == 0
    _scan_with_funnel("bullish")
    assert structure.STRUCTURE_CACHE.stats()["cache_entries"] > 0
```

Run: `python scripts/dev/testrun.py file tests/analysis_cache/test_analysis_cache_wiring.py`
Expected: both cases fail on `config.ANALYSIS_CACHE == "on"`.

- [ ] **Step 2: Pin the cache on, and see why the fixture is needed**

`tests/conftest.py`, in `_pin_dotenv_settings`: the second loop of V280-7 becomes

```python
    for attr in ("STREAM_MONITOR", "ALERT_EARLY_POST", "MARKETDATA_ASYNC"):
        monkeypatch.setattr(config, attr, "off")
    # Scans use the prefix cache as in production; `_fresh_structure_cache` empties it per test.
    monkeypatch.setattr(config, "ANALYSIS_CACHE", "on")
```

Run the file again. Expected: case 1 passes, case 2 fails on `cache_entries == 0` (when the file runs in one process,
in order).

- [ ] **Step 3: Add the fixture**

`tests/conftest.py`, directly before the fixture `_repin_dotenv_settings`:

```python
@pytest.fixture(autouse=True)
def _fresh_structure_cache():
    """v280: the analysis cache is on and process-wide, so every test starts with it
    empty and no result depends on which test ran before. A module not loaded yet
    starts empty by itself, so nothing is imported here."""
    structure = sys.modules.get("swingbot.core.scanning.structure")
    if structure is not None:
        structure.STRUCTURE_CACHE.clear()
```

- [ ] **Step 4: Run every suite that scans, and all the goldens**

```bash
python scripts/dev/testrun.py suite analysis-cache
python scripts/dev/testrun.py suite scanning
python scripts/dev/testrun.py suite scanning-early-post
python scripts/dev/testrun.py suite scanning-short-shock
python scripts/dev/testrun.py suite scanning-intraday
python scripts/dev/testrun.py file tests/tracking/test_log_trade_confidence_points.py
python scripts/dev/testrun.py file tests/planning/test_parity_manager_session.py
git status --short tests
```

Expected: `0 failed` each time; the last command lists only the two files of this task. Two kinds of failure can appear
in a file not named here. A telemetry row compared whole now says `"cache_mode": "on"` with counts instead of None: give
the assertion the live value. A test that fakes `_scan_one` or a trend-line builder with a fixed signature: let the fake
accept the live keyword. Name each such file in the report. A level or price that moves is neither: stop and return
`BLOCKED`, because that would mean the cache is not exact.

- [ ] **Step 5: Commit**

```bash
git add tests/conftest.py tests/analysis_cache/test_analysis_cache_wiring.py
git status --short
git -c user.email=caominhgiahuy@gmail.com commit -m "test(v280): the suite runs with the analysis cache on, emptied before each test (V280-18)"
```
