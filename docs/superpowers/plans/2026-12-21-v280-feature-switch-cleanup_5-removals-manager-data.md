# v280 — Feature-switch cleanup — Part 5: removals — manager, Alpaca flag, tape and rebuild

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-21-v280-feature-switch-cleanup-design.md](../specs/2026-12-21-v280-feature-switch-cleanup-design.md)
**Index:** [2026-12-21-v280-feature-switch-cleanup_0-index.md](2026-12-21-v280-feature-switch-cleanup_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope of this part: five switches go, one per task and one per commit. V280-19 removes `INTRADAY_MANAGER_V2`,
V280-20 `INTRADAY_RTH_ONLY`, V280-21 the `ALPACA_ENABLED` flag check, V280-22 `TAPE_SHARED_ENABLED` and V280-23
`PLAN_REBUILD_ENABLED`. Production runs the kept branch of all five today, so nothing a user sees changes.

Order: one at a time, in id order; all five edit `swingbot/config.py`, `.env.example` and `DEPLOY_HETZNER.md`.
A skipped task never blocks the next one. V280-20 needs V280-15's seam, V280-23 needs V280-17's, and each task
needs its parity golden recorded (parts 2 and 3).

Rules for every task here:

- **Step 1 is the eligibility gate** (index § Eligibility gate). Closed gate: no edit. Add one line under the index's
  `### Skipped removals`, commit only that line, and go to the next task:

  ```markdown
  - `<KEY>` (V280-<n>): check <1|2|3> failed -- <what was found>; earliest <YYYY-MM-DD>.
  ```

- **The parity tests and their goldens run unedited.** They are green before the first edit and green after the last
  one. A red parity test after the edit means the code is wrong. `git status --short` shows no golden and no
  `test_*parity*.py`.
- **Code is quoted as of 2026-12-29.** v281 and parts 1 to 4 land first, so find every anchor by its text. When a quoted
  line differs only by one of their edits, keep their text and take out the switch.
- **Production's `.env` keeps the key.** No task edits it and no task needs a production step. The loader ignores a key
  that is not in the schema, so the leftover line is harmless there (part 1, V280-2). It stays until no pre-v280 image
  is a rollback target. The later clean-up is in the index's `## Production changes`, waits for the partner's
  go-ahead, and is never run from here.
- **`tests/parity.py` keeps its row** for a removed switch: `pin_production` skips it, and the row is what lets an
  unedited harness still pass the name. The closing grep therefore also hits `tests/parity.py` and the `GUARDS`
  tuples of the parity tests. Those hits are expected; any hit under `swingbot/`, `scripts/` or `frontend/` is not.
- **Database.** Files under `tests/planning/`, `tests/scanning/`, `tests/commands/` and `tests/admin*/` use the shared
  `swing-db` container. Run `/replicate-prod-db` once per session first and run these files one at a time per
  checkout. Never create a container, never print a database URL.

# Phase 11 — The plan manager's two switches

### Task V280-19: Remove `INTRADAY_MANAGER_V2`

**Model:** sonnet — four early returns go; the "no manager yet" answers next to them must stay.

**Files:**
- Modify: `swingbot/config.py`, `.env.example`
- Modify: `swingbot/core/planning/plan_manager.py` (`run_manager_tick`, `last_poll_demand`, `last_poll_check_errors`, `run_notice_sweep`, the singleton comment)
- Modify: `swingbot/commands/scanning/loops.py` (`_run_plan_manager_tick` docstring), `swingbot/core/scanning/scan_run.py` (one comment)
- Modify: `tests/planning/test_trade_monitor_wiring.py`, `tests/planning/test_poll_demand.py`, `tests/planning/test_plan_manager_feed_ack.py`, `tests/planning/test_manager_singleton_staleness_repro.py`, `tests/commands/test_stream_monitor.py`, `tests/infra/test_config_flags.py`
- Modify: `docs/deploy/DOCKER.md`, `docs/deploy/DEPLOY_HETZNER.md`, `docs/claude/architecture.md`, `docs/features/features-plan-engine.md`

**Interfaces:**
- Consumes (V280-11b): `tests/planning/test_parity_manager_session.py` and its golden. Consumes (V280-2): the table
  under `### Settings removed by v280`.
- Produces: `run_manager_tick(woken: bool = False) -> list[PlanEvent]` and `run_notice_sweep() -> list[PlanEvent]`
  always reach the manager. `last_poll_demand() -> PollDemand | None` and
  `last_poll_check_errors() -> tuple[str, ...]` answer `None` and `()` while `_MANAGER is None`, never build it.

- [ ] **Step 1: Eligibility gate**

```bash
ls docs/superpowers/plans/implemented/2026-07-11-v2-unified-plan-engine.md
grep -n "INTRADAY_MANAGER_V2" docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
for f in run_manager_tick last_poll_demand last_poll_check_errors run_notice_sweep; do echo "== $f"; git log -s --since="21 days ago" --format="%h %cs %s" -L ":def $f(:swingbot/core/planning/plan_manager.py"; done
```

Open when: the plan file is listed; the read-back row says `true`, no rollback in 14 days, and the read-back is at
most 3 days old (otherwise repeat V280-1's read-only read-back first); and the newest commit that is not v280's was
deployed at least 14 days ago. Its release is the first line of
`git log --reverse --format="%h %cs %s" --grep="^release(bot)" <commit>..main`; its deploy time is in the read-back's
deploy list. On 2026-12-29 the newest was `39a0bbdca` (12-11, `run_manager_tick`).
Closed: write the `Skipped removals` line and stop.

- [ ] **Step 2: The parity net is green before the edit**

Run: `python scripts/dev/testrun.py file tests/planning/test_parity_manager_session.py`
Expected: `0 failed`. Red: stop, the golden and `main` already disagree.

- [ ] **Step 3: Change the tests**

- `tests/infra/test_config_flags.py::test_flags_default_to_fully_live`: replace the
  `assert config.INTRADAY_MANAGER_V2 is True` line with

```python
    assert not hasattr(config, "INTRADAY_MANAGER_V2")      # v280: the manager has no switch
```

- `tests/planning/test_trade_monitor_wiring.py`: delete `test_flag_off_is_a_noop` and the now unused `import os`.
  Rename `test_flag_on_polls_open_plans` to `test_a_tick_polls_open_plans` and
  `test_flag_on_still_expires_a_stale_pending_plan` to `test_a_tick_still_expires_a_stale_pending_plan`; the first
  one's docstring starts `The tick builds the manager and polls open plans.`
- `tests/planning/test_plan_manager_feed_ack.py`: delete `test_sweep_is_noop_when_manager_is_disabled`.
- `tests/planning/test_poll_demand.py`: delete `test_module_accessor_is_none_while_the_manager_is_off` and replace
  `test_module_accessor_never_builds_the_manager` with

```python
def test_module_accessors_never_build_the_manager(monkeypatch):
    monkeypatch.setattr(pm, "_MANAGER", None)
    monkeypatch.setattr(pm, "_manager", lambda: pytest.fail("must not build the manager"))
    assert pm.last_poll_demand() is None
    assert pm.last_poll_check_errors() == ()
    assert pm._MANAGER is None
```

- Delete every remaining `monkeypatch.setattr(config, "INTRADAY_MANAGER_V2", True)` line. `setattr` on a name that no
  longer exists raises, so none may stay. On 2026-12-29: `test_stream_monitor.py` 2,
  `test_manager_singleton_staleness_repro.py` 3, `test_plan_manager_feed_ack.py` 1, `test_poll_demand.py` 2,
  `test_trade_monitor_wiring.py` 5. Then:

Run: `git grep -n "INTRADAY_MANAGER_V2" -- tests`
Expected: `tests/infra/test_config_flags.py` (the new assertion), `tests/parity.py` and
`tests/planning/parity_session.py` (`GUARDS`), nothing else.

Run: `python scripts/dev/testrun.py file tests/infra/test_config_flags.py`
Expected: FAIL on the new assertion.

- [ ] **Step 4: Remove the switch from the code**

`swingbot/core/planning/plan_manager.py`; `config` is imported at module level, so the two local imports go with their
checks:

```python
def run_manager_tick(woken: bool = False) -> list[PlanEvent]:
    """One synchronous manager tick -- the trade_monitor loop calls this via
    asyncio.to_thread. The first tick builds the manager."""
    # Production reads the wall clock; poll's optional clock is test injection.
    # v263: a stream-woken pass says so; the 60 s tick's call is unchanged.
    return _manager().poll(woken=True) if woken else _manager().poll()
```

```python
def last_poll_demand() -> PollDemand | None:
    """v184: what the live manager's last poll() demanded and priced, for the
    stop-monitor stamp. None while the manager was never built (the plan side
    demanded nothing). Never builds the manager and never fetches."""
    if _MANAGER is None:
        return None
    return _MANAGER.last_poll_demand


def last_poll_check_errors() -> tuple[str, ...]:
    """Tickers whose plan step failed inside the last manager poll."""
    if _MANAGER is None:
        return ()
    return tuple(dict.fromkeys(_MANAGER.last_poll_check_errors))


def run_notice_sweep() -> list[PlanEvent]:
    """Re-send notices while no open position exists; this fetches no prices."""
    return _manager().resend_notices()
```

The comment above `_MANAGER: PlanManager | None = None` becomes

```python
# -- module singleton wiring the manager into the 60s trade_monitor loop -----
# (Task 71) -- None until the first tick (or notice sweep) builds it.
```

`swingbot/commands/scanning/loops.py::_run_plan_manager_tick`, first docstring line:
`"""v2 plan lifecycle tick (the first tick builds the manager).`

`swingbot/core/scanning/scan_run.py`, the comment in `_record_paper_trade`: `the intraday PlanManager` /
`(INTRADAY_MANAGER_V2) both read from.` becomes `the intraday PlanManager` / `both read from.`

`swingbot/config.py`: delete the whole `Field("INTRADAY_MANAGER_V2", …)` call, and in
`_SEARCH_CLASSES["live_only"]` change `"OPEX_NEAR_CLOSE_SUPPRESS_MINUTES", "INTRADAY_MANAGER_V2",` to
`"OPEX_NEAR_CLOSE_SUPPRESS_MINUTES",`. (`search_class` is stamped by name from that table: a name without a field
stays silently, so check it by eye.)

`.env.example`: delete

```text
# 60s monitor drives the plan lifecycle (fills, BE moves, partials, trail)
# with a Discord alert per transition; !plans shows the live board.
INTRADAY_MANAGER_V2=true
```

and in the section's opening comment `(on/true/true)` or what V280-5 left of it becomes `(on)`: `PLAN_ENGINE_V2` is the
only rollout flag left.

- [ ] **Step 5: Documentation**

`docs/deploy/DOCKER.md` § Plan Engine v2 rollout flags (text as V280-5 leaves it) becomes

```markdown
### Plan Engine v2 rollout flag

One hot-reloadable `.env` flag stages the v2 plan engine rollout
(details in the README's "Plan Engine v2" section): `PLAN_ENGINE_V2`
(`off`/`shadow`/`on`). It **defaults to fully live** (`on`) so a fresh deployment
runs the validated engine immediately — flipping it requires no
container restart (hot reload picks it up). If you'd rather stage the
rollout yourself: run `shadow` for ≥5 scan sessions and check
`python scripts/reports/shadow_parity_report.py` before flipping `on`.
```

`docs/claude/architecture.md`: ``Rollout flags (`PLAN_ENGINE_V2`` … `` `INTRADAY_MANAGER_V2`) are documented in`` becomes
``The rollout flag (`PLAN_ENGINE_V2` off/shadow/on) is documented in``. `AGENTS.md` does not name the key: no line there.

`docs/features/features-plan-engine.md` (V280-5 already took `SCALE_OUT_ENABLED` out):

- `Rollout is gated by two flags (both in` becomes `Rollout is gated by one flag (in`;
- delete the `` | `INTRADAY_MANAGER_V2` | … | `` row and put its content, which is still true, after the table:

```markdown
The plan manager has no switch: the 60s monitor manages the full plan lifecycle
(PENDING → ACTIVE → PARTIAL → CLOSED) — entry triggers, break-even moves, TP1
partials, runner trail, invalidation — with a Discord alert per transition.
`!plans` shows the live board.
```

- `` **Defaults ship fully live** (`PLAN_ENGINE_V2=on`, `INTRADAY_MANAGER_V2=true`) `` becomes
  `` **The default ships fully live** (`PLAN_ENGINE_V2=on`) ``, and the closing
  `→ enable the manager.` clause goes.

`docs/deploy/DEPLOY_HETZNER.md` § Settings removed by v280, one row:

```markdown
| `INTRADAY_MANAGER_V2` | `true` | V280-19 |
```

- [ ] **Step 6: Run the tests and the leftover check**

```bash
python scripts/dev/testrun.py file tests/planning/test_parity_manager_session.py
python scripts/dev/testrun.py file tests/planning/test_trade_monitor_wiring.py
python scripts/dev/testrun.py file tests/planning/test_poll_demand.py
python scripts/dev/testrun.py file tests/planning/test_plan_manager_feed_ack.py
python scripts/dev/testrun.py file tests/planning/test_manager_singleton_staleness_repro.py
python scripts/dev/testrun.py file tests/commands/test_stream_monitor.py
python scripts/dev/testrun.py file tests/infra/test_config_flags.py
python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
python scripts/dev/complexity_gate.py
git status --short
git grep -n "INTRADAY_MANAGER_V2" -- . ':!docs/superpowers'
```

Expected: every file `0 failed`; the gate passes; `git status` lists no golden and no parity test. The grep hits the
`DEPLOY_HETZNER.md` row, `tests/infra/test_config_flags.py`, `tests/parity.py` and `tests/planning/parity_session.py`.

- [ ] **Step 7: Commit**

```bash
git add swingbot/config.py .env.example swingbot/core/planning/plan_manager.py swingbot/commands/scanning/loops.py swingbot/core/scanning/scan_run.py tests/planning/test_trade_monitor_wiring.py tests/planning/test_poll_demand.py tests/planning/test_plan_manager_feed_ack.py tests/planning/test_manager_singleton_staleness_repro.py tests/commands/test_stream_monitor.py tests/infra/test_config_flags.py docs/deploy/DOCKER.md docs/deploy/DEPLOY_HETZNER.md docs/claude/architecture.md docs/features/features-plan-engine.md
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): the plan manager always runs; INTRADAY_MANAGER_V2 removed (V280-19)"
```

### Task V280-20: Remove `INTRADAY_RTH_ONLY`

**Model:** sonnet — one branch behind V280-15's seam, then a mechanical sweep of about twenty test files.

**Files:**
- Modify: `swingbot/config.py`, `.env.example`
- Modify: `swingbot/core/planning/plan_manager.py` (`_tick_session`; the docstrings of `_arms_near_stop` and `_poll_window`)
- Modify: `swingbot/core/market/session.py` (`is_quiet_hours` docstring), `swingbot/core/analytics/override_verdict.py` (`EXIT_ENGINE_CONFIG`)
- Modify: `tests/planning/test_tick_session.py` (V280-15), every test file with a `True` pin (`git grep`; 20 more on 2026-12-29), `tests/infra/test_config_flags.py`, `tests/.audit-keep.toml`, `docs/superpowers/results/2026-12-07-v268-protected-inventory.json`
- Modify: `docs/claude/known-traps.md`, `docs/deploy/DEPLOY_HETZNER.md`

**Interfaces:**
- Consumes (V280-15): `plan_manager._tick_session(now) -> bool | None`, the only reader of the switch, and
  `tests.helpers.always_open_manager(monkeypatch) -> None`, which patches it to `True`. Consumes (V280-11b): the
  session golden.
- Produces: `_tick_session(now=None)` = `None` outside `_poll_window(now)`, else `is_regular_session(now)`.
  `always_open_manager` stays: it is a test seam now, not a stand-in for the switch.

The name misleads: with the switch on, the manager does not run in regular hours only. It runs whenever `_poll_window`
is open (every live phase under `SESSION_MODEL=23x5`, the hours outside the Berlin quiet window under `rth`). That is
production, and it is what stays. The branch that goes is the pre-v64 "every tick, round the clock".

- [ ] **Step 1: Eligibility gate**

```bash
ls docs/superpowers/plans/implemented/2026-08-28-v64-live-exit-parity.md
grep -n "INTRADAY_RTH_ONLY" docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
git log -s --since="21 days ago" --format="%h %cs %s" -L '/def poll(/,/^    def /:swingbot/core/planning/plan_manager.py'
git log -s --since="21 days ago" --format="%h %cs %s" -L ":def _poll_window(:swingbot/core/planning/plan_manager.py"
```

Open when: the plan file is listed; the read-back row says `true`, no rollback in 14 days, read-back at most 3 days old
(otherwise repeat it first); and the newest commit that is not v280's (V280-15 edits `poll` and does not count) was
deployed at least 14 days ago. Its release is the first line of
`git log --reverse --format="%h %cs %s" --grep="^release(bot)" <commit>..main`; its deploy time is in the read-back's
deploy list. On 2026-12-29 the newest was `8294ea61b` (12-13, v267, on `main` 12-15).
Closed: write the `Skipped removals` line and stop.

- [ ] **Step 2: The parity net is green before the edit**

Run: `python scripts/dev/testrun.py file tests/planning/test_parity_manager_session.py`
Expected: `0 failed`.

Run: `git grep -n "config.INTRADAY_RTH_ONLY" -- swingbot`
Expected: `plan_manager.py` once, inside `_tick_session`, and the `session.py` docstring. A second reader: stop,
`BLOCKED` (V280-15's contract is broken).

- [ ] **Step 3: Write the failing test**

`tests/infra/test_config_flags.py`: replace `test_intraday_rth_only_defaults_on` with

```python
def test_the_managers_clock_has_no_switch():
    """v280: SESSION_MODEL alone decides when the plan manager runs."""
    assert "INTRADAY_RTH_ONLY" not in {f.key for f in config.FIELDS}
    assert not hasattr(config, "INTRADAY_RTH_ONLY")
```

`tests/planning/test_tick_session.py` (V280-15 wrote it to prove the seam against the old two conditions, which are
about to go): delete `_before_v280`, `test_every_half_hour_reads_as_before`,
`test_the_seam_is_the_only_reader_of_the_switch`, `FRIDAY`, `GRID` and `import inspect`; cut the module docstring to its
first sentence. Add the fixed readings, which hold before and after this task:

```python
PAUSE = dt.datetime(2026, 8, 27, 20, 30, tzinfo=US_MARKET_TZ)
SATURDAY = dt.datetime(2026, 8, 29, 12, 0, tzinfo=US_MARKET_TZ)
```

```python
@pytest.mark.invariant
@pytest.mark.parametrize("model, now, reading", [
    ("23x5", RTH, True), ("23x5", AFTER, False), ("23x5", QUIET, False),
    ("23x5", PAUSE, None), ("23x5", SATURDAY, None),
    ("rth", RTH, True), ("rth", AFTER, False),
    ("rth", QUIET, None), ("rth", PAUSE, None), ("rth", SATURDAY, None)])
def test_none_while_it_sleeps_else_whether_the_hour_is_regular(monkeypatch, model, now, reading):
    monkeypatch.setattr(config, "SESSION_MODEL", model)
    assert pm._tick_session(now) is reading
```

Its other tests stay.

Run: `python scripts/dev/testrun.py file tests/planning/test_tick_session.py`
Expected: `0 failed` (the switch is still there and on).

Run: `python scripts/dev/testrun.py file tests/infra/test_config_flags.py`
Expected: FAIL on `assert "INTRADAY_RTH_ONLY" not in …`; this is the test that drives the removal.

- [ ] **Step 4: Remove the switch from the code**

`swingbot/core/planning/plan_manager.py`:

```python
def _tick_session(now=None) -> bool | None:
    """The manager's one reading of the clock for a poll: None = it sleeps, else
    whether `now` counts as the regular session."""
    if not _poll_window(now):
        return None
    return is_regular_session(now)
```

- `_arms_near_stop` docstring: `under rth in the regular NYSE session only, whatever INTRADAY_RTH_ONLY says."""` →
  `under rth in the regular NYSE session only."""`
- `_poll_window` docstring: `Whether poll() steps plans at all (INTRADAY_RTH_ONLY on). 23x5:` →
  `Whether poll() steps plans at all. 23x5:`
- `PlanManager.poll` itself does not change. `git grep -n "INTRADAY_RTH_ONLY" -- swingbot/core/planning` is empty now.

`swingbot/core/market/session.py::is_quiet_hours` docstring:
`The bounds are read from ``config`` rather than passed in, the same way` /
```` ``plan_manager`` already reads ``config.INTRADAY_RTH_ONLY`` directly. ```` becomes

```text
    The bounds are read from ``config`` on every call rather than passed in,
    so a hot reload applies at once.
```

`swingbot/core/analytics/override_verdict.py`: drop `"INTRADAY_RTH_ONLY", ` from `EXIT_ENGINE_CONFIG`. Both edits belong
in this commit: `tests/analytics/test_override_verdict.py` reads the engine modules as text, so the docstring alone
kept the name required. Effect: the `engine_config` snapshot (and its sha256) of a verdict recorded later lacks this
one name. Nothing compares the hash of an old record, and no exit reads the switch.

`swingbot/config.py`: delete the whole `Field("INTRADAY_RTH_ONLY", …)` call and the line `"INTRADAY_RTH_ONLY",` in
`_SEARCH_CLASSES["live_only"]`.

`.env.example`: delete

```text
# Restrict live plan transitions to regular US market hours.
INTRADAY_RTH_ONLY=true
```

- [ ] **Step 5: Sweep the tests**

Delete the four tests of the retired branch, the ones V280-15 left on the switch:

- `test_plan_manager_session.py::test_flag_off_restores_round_the_clock_behaviour`
- `test_plan_manager_poll_window.py::test_rth_only_off_still_runs_the_full_machine_round_the_clock`
- `test_plan_manager_live_gate.py::test_rth_only_off_steps_through_the_pause`
- `test_near_stop_event.py::test_extended_hours_stay_unarmed_without_the_rth_gate` (`test_extended_hours_never_arm_it`
  keeps the rule)

`tests/.audit-keep.toml`: delete the two entries that name the first two of them.

`docs/superpowers/results/2026-12-07-v268-protected-inventory.json`: delete the one row
`tests/planning/test_plan_manager_poll_window.py::test_rth_only_off_still_runs_the_full_machine_round_the_clock`.
`tests/dev/test_audit_inventory.py::test_every_inventoried_guard_still_exists` fails on a row whose test is gone. This
guard is retired with its mode, not moved: no live test proves the round-the-clock path, so a `[renamed]` entry would be
false. Edit by hand; `test_audit.py inventory --write` would rewrite the whole list. `generated` and `marker_count` stay.

Then `git grep -n "INTRADAY_RTH_ONLY" -- tests` and delete every `True` pin. On 2026-12-29, one each unless noted:
`tests/commands/test_stream_monitor.py` and, under `tests/planning/`, `test_near_stop_event.py`,
`test_plan_manager_be_session.py`, `_continuity`, `_ext_brake`, `_ext_entries`, `_ext_exits`, `_ext_feed`, `_feed`,
`_fills`, `_live_gate`, `_market_open`, `_poll_window`, `_runner_session`, `_session` (2),
`test_poll_demand.py`, `test_trade_monitor_wiring.py` (2), `test_turtle_soup_auction.py`, `test_v267_net_r.py`,
`test_v267_validity.py`.

- `test_tick_session.py::_pins` has one too.
- The `_rth_on` fixtures in `_be_session`, `_fills` and `_runner_session` hold nothing else: delete the whole fixture.
- In `test_poll_demand.py` and `test_trade_monitor_wiring.py` delete only the `config` pin. The line below it,
  `monkeypatch.setattr(pm, "_tick_session", _REAL_TICK_SESSION)`, stays: it is what opens the real clock.
- Now unused imports go: `config` and `pytest` in `_be_session` and `_runner_session`, `config` in
  `test_poll_demand.py`.
- `test_plan_manager_session.py`: `config` stays, it still pins `SESSION_MODEL`.

Run: `git grep -n "INTRADAY_RTH_ONLY" -- tests`
Expected: `tests/infra/test_config_flags.py`, `tests/parity.py`, `tests/planning/parity_session.py` (`GUARDS`).

- [ ] **Step 6: Documentation**

`docs/claude/known-traps.md` § The full state machine now runs across the whole Berlin-local active window:

- table header `` | Clock (with `INTRADAY_RTH_ONLY` on) | Path | What it may do | `` →
  `` | Clock (`SESSION_MODEL=rth`) | Path | What it may do | ``
- `` `poll()` in normal (`INTRADAY_RTH_ONLY` on) operation** — nothing calls them. `` →
  `` `poll()`** — nothing calls them. ``

`AGENTS.md` does not name the key, so it gets no line; it has no room for one either.

`docs/deploy/DEPLOY_HETZNER.md` § Settings removed by v280, one row:

```markdown
| `INTRADAY_RTH_ONLY` | `true` | V280-20 |
```

- [ ] **Step 7: Run the tests and the leftover check**

```bash
python scripts/dev/testrun.py file tests/planning/test_parity_manager_session.py
python scripts/dev/testrun.py file tests/commands/test_stream_tape_parity.py
python scripts/dev/testrun.py file tests/infra/test_config_flags.py
python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py
python scripts/dev/testrun.py file tests/analytics/test_override_verdict.py
python scripts/dev/testrun.py file tests/market/test_session.py
python scripts/dev/testrun.py file tests/commands/test_stream_monitor.py
python scripts/dev/testrun.py file tests/dev/test_audit_protect.py
python scripts/dev/testrun.py file tests/dev/test_audit_inventory.py
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
for f in $(git diff --name-only -- tests/planning); do python scripts/dev/testrun.py file "$f"; done
python scripts/dev/complexity_gate.py
git status --short
git grep -n "INTRADAY_RTH_ONLY" -- . ':!docs/superpowers'
```

Expected: every file `0 failed`; the gate passes (`--update` if it reports `poll` as improved); no golden and no parity
test in `git status`. The grep hits the `DEPLOY_HETZNER.md` row, `tests/infra/test_config_flags.py`, `tests/parity.py`
and `tests/planning/parity_session.py`.

- [ ] **Step 8: Commit**

```bash
git add swingbot/config.py .env.example swingbot/core/planning/plan_manager.py swingbot/core/market/session.py swingbot/core/analytics/override_verdict.py tests/planning tests/commands/test_stream_monitor.py tests/infra/test_config_flags.py tests/.audit-keep.toml docs/superpowers/results/2026-12-07-v268-protected-inventory.json docs/claude/known-traps.md docs/deploy/DEPLOY_HETZNER.md
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): the session model alone sets the manager's clock; INTRADAY_RTH_ONLY removed (V280-20)"
```

# Phase 12 — The Alpaca flag, the shared tape and the rebuild

### Task V280-21: Remove the `ALPACA_ENABLED` flag check

**Model:** opus — it decides which provider prices live trades; only the flag goes, every yfinance fallback stays.

**Files:**
- Modify: `swingbot/config.py`, `.env.example`
- Modify: `swingbot/core/marketdata/providers/router.py` (docstring, `_active_provider`, `stats`), `swingbot/core/marketdata/daily_delta.py` (`basis_for`), `swingbot/core/marketdata/data_store.py` (`_intraday_provider`)
- Modify: `swingbot/admin/api_v1/risk.py` (`_data_sources_summary`), `swingbot/core/analytics/fingerprints.py` (`CONFIG_KEYS`)
- Delete: `tests/marketdata/test_alpaca_killswitch.py` (its five tests move to `tests/marketdata/test_provider_router.py`)
- Modify: `tests/infra/test_config_alpaca.py`, `tests/test_config_v162_keys.py`, `tests/admin/test_api_v1_risk.py`, `tests/admin_snapshots/test_prebuilt_switch.py`, `tests/admin_snapshots/test_bars_signature.py`, and every file with the pin (Step 5)
- Modify: `docs/deploy/DEPLOY_HETZNER.md`

**Interfaces:**
- Consumes (V280-13, V280-14): `tests/marketdata/test_fetch_parity.py` and
  `tests/admin_perf/test_production_mode_goldens.py` with their goldens. Both set an Alpaca key themselves.
- Produces: `router.stats()["enabled"]` and the Risk payload's `scan_health.data_sources.enabled` =
  `bool(config.ALPACA_API_KEY_ID)`. `basis_for(ticker)` and `_intraday_provider(symbol)` depend on eligibility alone.
  `ALPACA_ENABLED` leaves `fingerprints.CONFIG_KEYS`.

What stays, and is easy to break: a keyless install, an ineligible symbol, an Alpaca miss and an open breaker all still
go to yfinance. `basis_for` and `_intraday_provider` do **not** get a key check: today, with the flag on and no key, an
eligible symbol already keeps its Alpaca cache folder and count bucket, and `write_daily` refuses a yfinance frame there.
Adding the check would move a keyless install's cache, which is a new behaviour.

- [ ] **Step 1: Eligibility gate**

```bash
ls docs/superpowers/plans/implemented/2026-09-26-v106-alpaca-data-provider.md
grep -n "ALPACA_ENABLED" docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
R=swingbot/core/marketdata
for a in _active_provider:$R/providers/router.py stats:$R/providers/router.py basis_for:$R/daily_delta.py _intraday_provider:$R/data_store.py; do echo "== $a"; git log -s --since="21 days ago" --format="%h %cs %s" -L ":def ${a%%:*}(:${a#*:}"; done
```

Open when: the plan file is listed; the read-back row says `true`, no rollback in 14 days, read-back at most 3 days old
(otherwise repeat it first); and the newest commit that is not v280's was deployed at least 14 days ago. Its release is
the first line of `git log --reverse --format="%h %cs %s" --grep="^release(bot)" <commit>..main`; its deploy time is in
the read-back's deploy list. On 2026-12-29 the newest was `ed9e2afcf` (12-12, v266, `basis_for`).
Closed: write the `Skipped removals` line and stop.

One more condition, because the key now does what the flag did: production must have a key. It is a secret, so never read
it; read its effect. On the live admin's System page, Providers tab, the data source shows a fallback percentage well
below 100 % (`GET /api/v1/risk`, `scan_health.data_sources.fallback_rate`; `null` means Alpaca was never asked). The
name `Alpaca · IEX` alone proves nothing: today it only repeats the flag. No such percentage: stop and ask.

- [ ] **Step 2: The parity net is green before the edit**

```bash
python scripts/dev/testrun.py file tests/marketdata/test_fetch_parity.py
python scripts/dev/testrun.py file tests/admin_perf/test_production_mode_goldens.py
git grep -n "ALPACA_ENABLED" -- swingbot scripts bot.py admin_ui.py
```

Expected: `0 failed` twice. The grep shows `config.py`, `router.py` (3, one in the docstring), `daily_delta.py`,
`data_store.py`, `risk.py` and `fingerprints.py`. Another reader: stop, `BLOCKED`.

- [ ] **Step 3: Write the failing tests**

`tests/infra/test_config_alpaca.py`: drop `"ALPACA_ENABLED", ` from the key list, drop the comment block
`# v106 soak (T13) accepted …` and the `assert keys["ALPACA_ENABLED"].default == "true"` line below it, and replace
`test_alpaca_enabled_by_default_is_harmless_without_keys` with

```python
def test_the_keys_are_the_only_switch():
    """v280: a fresh install has no keys, so everything comes from yfinance
    (test_provider_router.py's keyless tests)."""
    assert "ALPACA_ENABLED" not in {f.key for f in config.FIELDS}
    assert not hasattr(config, "ALPACA_ENABLED")
    assert config.ALPACA_API_KEY_ID == ""
```

`tests/admin/test_api_v1_risk.py`, directly before `test_fallback_rate_pools_daily_frames_and_live_prices`:

```python
@pytest.mark.parametrize("key, enabled", [("k", True), ("", False)])
def test_data_sources_enabled_means_a_key_is_set(monkeypatch, key, enabled):
    from swingbot import config
    from swingbot.admin.api_v1 import risk
    from swingbot.core.marketdata.providers import router

    monkeypatch.setattr(config, "ALPACA_API_KEY_ID", key)
    assert risk._data_sources_summary([])["enabled"] is enabled
    assert router.stats()["enabled"] is enabled
```

and in `test_scan_health_summarises_data_sources` delete the `ALPACA_ENABLED` pin and change the first assertion to

```python
    assert ds["enabled"] is False and ds["feed"] == "iex"      # the suite runs without a key
```

(Do not set a key in that test: it asks the whole page, and a key would build a real provider.)

Run: `python scripts/dev/testrun.py file tests/infra/test_config_alpaca.py`, then
`python scripts/dev/testrun.py file tests/admin/test_api_v1_risk.py`
Expected: FAIL on the new config test, on the `("", False)` case and on `ds["enabled"] is False`.

- [ ] **Step 4: Remove the flag from the code**

- `router.py`, module docstring: `` so with ALPACA_ENABLED off `` → `` so without an Alpaca key ``.
- `router.py::_active_provider`: `if not config.ALPACA_ENABLED or not config.ALPACA_API_KEY_ID:` →
  `if not config.ALPACA_API_KEY_ID:`
- `router.py::stats`: `"enabled": bool(config.ALPACA_ENABLED)` → `"enabled": bool(config.ALPACA_API_KEY_ID)`
- `daily_delta.py::basis_for`: `if config.ALPACA_ENABLED and is_alpaca_eligible(ticker):` → `if is_alpaca_eligible(ticker):`
- `data_store.py::_intraday_provider`: `return PROVIDER_ALPACA if is_alpaca_eligible(symbol) else PROVIDER_YF`
- `risk.py::_data_sources_summary`: `"enabled": bool(config.ALPACA_API_KEY_ID),` and, in the docstring after
  `how often Alpaca misses.`, the sentence "`enabled` means an Alpaca key is configured."
- `fingerprints.py::CONFIG_KEYS`: drop `"ALPACA_ENABLED", `; its comment loses `bar basis, `. The prebuilt views get a new
  fingerprint and rebuild once after the deploy, as after any deploy that touches `swingbot/core/analytics/`.

`swingbot/config.py`: delete the whole `Field("ALPACA_ENABLED", …)` call. What its help said moves to the key it now
depends on:

```python
    Field("ALPACA_API_KEY_ID", "ALPACA_API_KEY_ID", "Data Sources", "Alpaca API key ID",
          type="password", sensitive=True, default="",
          help="From the Alpaca dashboard (paper or live account; market data is the same). "
               "With both keys set, live daily bars, 1h bars and last-trade prices of US "
               "stocks and ETFs come from Alpaca, falling back per symbol to yfinance. "
               "Without them everything comes from yfinance."),
```

`.env.example`: delete `ALPACA_ENABLED=true`; the block's comment becomes

```text
# --- Alpaca market data (v106) -- live path only, yfinance fallback ---
# With both keys set, US stocks and ETFs come from Alpaca; without them everything
# comes from yfinance. Bars are always SIP (>=15 min old); the live last-trade feed
# is 'iex' on the free plan.
ALPACA_API_KEY_ID=
```

- [ ] **Step 5: Move and sweep the tests**

**The kill-switch file.** Its five tests pin exactly what yfinance is asked for when Alpaca is out. Without the flag the
keyless install is that case, so they move to the end of `tests/marketdata/test_provider_router.py` with unchanged
bodies. Save as a throwaway script in the session's scratch directory, run it from the checkout root, then delete it:

```python
"""V280-21, throwaway: the kill-switch tests become the router's keyless tests."""
import pathlib
import re

OLD = pathlib.Path("tests/marketdata/test_alpaca_killswitch.py")
NEW = pathlib.Path("tests/marketdata/test_provider_router.py")
SECTION = '''

# --- no Alpaca key: every live-path fetch is the pre-v106 yfinance call (v280, from the
#     v106 kill-switch characterization) ---------------------------------------------

_OHLCV = ["Open", "High", "Low", "Close", "Volume"]
_DAYS = pd.DatetimeIndex(["2026-09-24", "2026-09-25"])


@pytest.fixture
def keyless(monkeypatch):
    monkeypatch.setattr(config, "ALPACA_API_KEY_ID", "")
    monkeypatch.setattr(data_mod, "_price_cache", {})
    monkeypatch.setattr(data_mod, "_last_good_batch_price", {})
    router.reset()
    yield
    router.reset()


'''
IMPORT = "from swingbot.core.marketdata.providers import router\n"

body = OLD.read_text(encoding="utf-8")
body = body[body.index("def _yf_batch_frame"):].replace("_FIELDS", "_OHLCV")
body = body.replace("_unchanged_when_disabled(monkeypatch", "_keyless_asks_yfinance_as_before_v106(monkeypatch")
body, moved = re.subn(r"def (test_\w+)\(monkeypatch", r"def \1(keyless, monkeypatch", body)
assert moved == 5, moved
text = NEW.read_text(encoding="utf-8")
assert text.count(IMPORT) == 1
text = text.replace(IMPORT, "from swingbot.core.marketdata import data as data_mod\n"
                            "from swingbot.core.marketdata import data_store\n" + IMPORT)
NEW.write_text(text.rstrip("\n") + "\n" + SECTION + body, encoding="utf-8", newline="\n")
OLD.unlink()
```

**Off pins that mean "no Alpaca".** `tests/conftest.py` clears the key for every test, so a file without an `enabled`
fixture is keyless already:

| File | Change |
|---|---|
| `test_provider_router.py` | the three `"ALPACA_ENABLED", False` pins → `"ALPACA_API_KEY_ID", ""`; `test_disabled_is_pure_yfinance` → `test_keyless_is_pure_yfinance`, `test_daily_bars_between_disabled_returns_nothing` → `test_daily_bars_between_keyless_returns_nothing` |
| `test_router_ask_hooks.py` | the `False` pin → `"ALPACA_API_KEY_ID", ""` (its fixture sets a key); the test → `test_split_alpaca_without_a_key_sends_everything_to_yfinance` |
| `test_minute_bars.py` | delete the `False` pin; the test → `test_without_a_key_it_is_none_without_a_call` |
| `test_data_spot.py`, `test_provider_router_spot.py` | delete the `False` pin in the autouse fixture |
| `tests/scanning/test_scan_telemetry_sources.py` | delete the pin and that test's now unused `from swingbot import config` |
| `test_daily_delta.py` | `test_basis_for_routes_by_eligibility_and_the_alpaca_switch(monkeypatch)` → `test_basis_for_routes_by_eligibility()`; both pins and the last assertion (`BASIS_YF` for `AAPL`) go |
| `test_daily_delta_rth_basis.py` | in `test_basis_for_follows_the_switch_on_every_call` the `False` pin and the assertion below it go |

(Files without a folder are in `tests/marketdata/`.)

**On pins.** `git grep -n "ALPACA_ENABLED" -- tests` and delete each: whole `setattr` lines in
`test_daily_delta_rth_basis.py`, `test_data_alpaca_routing.py`, `test_provider_router.py`, `test_provider_router_spot.py`,
`test_router_ask_hooks.py`, `test_router_call_events.py`, `test_router_shared_budget.py`, `test_universe.py`; one entry of
a tuple or dict in `test_minute_bars.py`, `test_provider_router_robust.py`, `tests/scanning/test_cold_fetch_splice.py`,
`tests/scanning/test_crawl_delta_path.py`, `tests/commands/test_trade_monitor_shared_quote.py`.

**The rest:**

- `test_data_alpaca_routing.py` docstring: `` when`` / ``ALPACA_ENABLED is on `` → `` when an`` / ``Alpaca key is set ``.
- `tests/test_config_v162_keys.py`: delete `test_alpaca_enabled_help_no_longer_says_backtests_never_use_alpaca`.
- `tests/admin_snapshots/test_prebuilt_switch.py`: `assert {"CURRENCY_SYMBOL", "ALPACA_ENABLED"} <= set(fp.CONFIG_KEYS)`
  → `assert "CURRENCY_SYMBOL" in fp.CONFIG_KEYS`.
- `tests/admin_snapshots/test_bars_signature.py`, comment: `# an ALPACA_ENABLED flip` → `# another daily cache`.

- [ ] **Step 6: Documentation**

No guide chapter, runbook, skill, `docs/claude/` file or `AGENTS.md` line names the key (checked 2026-12-29).
`docs/deploy/DEPLOY_HETZNER.md` § Settings removed by v280, one row:

```markdown
| `ALPACA_ENABLED` | `true` | V280-21 |
```

- [ ] **Step 7: Run the tests and the leftover check**

```bash
python scripts/dev/testrun.py file tests/marketdata/test_fetch_parity.py
python scripts/dev/testrun.py file tests/admin_perf/test_production_mode_goldens.py
python scripts/dev/testrun.py suite market-data
python scripts/dev/testrun.py file tests/infra/test_config_alpaca.py
python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py
python scripts/dev/testrun.py file tests/test_config_v162_keys.py
python scripts/dev/testrun.py file tests/admin/test_api_v1_risk.py
python scripts/dev/testrun.py file tests/admin_snapshots/test_prebuilt_switch.py
python scripts/dev/testrun.py file tests/admin_snapshots/test_bars_signature.py
python scripts/dev/testrun.py file tests/scanning/test_cold_fetch_splice.py
python scripts/dev/testrun.py file tests/scanning/test_crawl_delta_path.py
python scripts/dev/testrun.py file tests/scanning/test_scan_telemetry_sources.py
python scripts/dev/testrun.py file tests/commands/test_trade_monitor_shared_quote.py
python scripts/dev/complexity_gate.py
git status --short
git grep -n "ALPACA_ENABLED" -- . ':!docs/superpowers'
```

Expected: `0 failed` everywhere; the gate passes; no golden and no parity test in `git status`. The grep hits the
`DEPLOY_HETZNER.md` row, `tests/infra/test_config_alpaca.py`, `tests/parity.py` and the `GUARDS` of
`tests/marketdata/test_fetch_parity.py` and `tests/admin_perf/` (V280-14's file).

- [ ] **Step 8: Commit**

```bash
git add swingbot/config.py .env.example swingbot/core/marketdata swingbot/admin/api_v1/risk.py swingbot/core/analytics/fingerprints.py tests/marketdata tests/infra/test_config_alpaca.py tests/test_config_v162_keys.py tests/admin/test_api_v1_risk.py tests/admin_snapshots tests/scanning/test_cold_fetch_splice.py tests/scanning/test_crawl_delta_path.py tests/scanning/test_scan_telemetry_sources.py tests/commands/test_trade_monitor_shared_quote.py docs/deploy/DEPLOY_HETZNER.md
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): Alpaca serves whenever its keys are set; ALPACA_ENABLED removed (V280-21)"
```

### Task V280-22: Remove `TAPE_SHARED_ENABLED`

**Model:** sonnet — two one-line conditions; both still hang on `MARKETDATA_LAYER`, which must keep working.

**Files:**
- Modify: `swingbot/config.py`, `.env.example`
- Modify: `swingbot/commands/scanning/loops.py` (`tape_feed`), `swingbot/admin/api_v1/market.py` (`_tape_shared`)
- Modify: `frontend/src/app/api/models.ts` (a comment)
- Modify: `tests/conftest.py`, `tests/admin/test_api_v1_tape.py`, `tests/commands/test_tape_feed_loop.py`, `tests/commands/test_tape_feed_overnight.py`, `tests/test_config_v171_keys.py`, `tests/test_config_v280_keys.py`
- Modify: `docs/claude/architecture.md`, `docs/claude/known-traps.md`, `docs/deploy/DEPLOY_HETZNER.md`

**Interfaces:**
- Consumes (V280-12b): `tests/commands/test_stream_tape_parity.py` and its golden. Consumes (V280-8):
  `V280_DEFAULTS`.
- Produces: `market._tape_shared() -> bool` = `config.MARKETDATA_LAYER == "on"`; V280-38 removes that check with the
  layer. `tests/test_config_v280_keys.py::REMOVED: tuple[str, ...]`; V280-23 adds its key.

The per-process path (`_tape_quotes_direct`) stays: it still serves every symbol that is not a tape symbol, and it is the
rollback while `MARKETDATA_LAYER=off` exists.

- [ ] **Step 1: Eligibility gate**

```bash
ls docs/superpowers/plans/implemented/2026-10-16-v171-shared-market-data-fetch_0-index.md
grep -n "TAPE_SHARED_ENABLED" docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
git log -s --since="21 days ago" --format="%h %cs %s" -L ":def tape_feed(:swingbot/commands/scanning/loops.py"
git log -s --since="21 days ago" --format="%h %cs %s" -L ":def _tape_shared(:swingbot/admin/api_v1/market.py"
```

Open when: the plan file is listed; the read-back row says `true`, no rollback in 14 days, read-back at most 3 days old
(otherwise repeat it first); and the newest commit that is not v280's was deployed at least 14 days ago. Its release is
the first line of `git log --reverse --format="%h %cs %s" --grep="^release(bot)" <commit>..main`; its deploy time is in
the read-back's deploy list. On 2026-12-29 the newest was `2f21bac15` (12-13, v267, on `main` 12-15, `tape_feed`).
Closed: write the `Skipped removals` line and stop.

- [ ] **Step 2: The parity net is green before the edit**

Run: `python scripts/dev/testrun.py file tests/commands/test_stream_tape_parity.py`
Expected: `0 failed`.

- [ ] **Step 3: Change the tests**

`tests/test_config_v280_keys.py`: delete the `"TAPE_SHARED_ENABLED": "true",` row of `V280_DEFAULTS` and add, if no
earlier removal of this plan has added it yet:

```python
#: Switches v280 removed. A removal task moves its key here from V280_DEFAULTS.
REMOVED = ("TAPE_SHARED_ENABLED",)


@pytest.mark.parametrize("key", REMOVED)
def test_a_removed_switch_is_gone(key):
    assert key not in {f.key for f in config.FIELDS}
    assert not hasattr(config, key)
```

`tests/commands/test_tape_feed_loop.py`: delete the pin in the `feed` fixture and replace
`test_flag_off_or_layer_not_on_does_nothing` with

```python
@pytest.mark.parametrize("mode", ["off", "count"])
def test_a_layer_that_is_not_on_does_nothing(feed, monkeypatch, mode):
    monkeypatch.setattr(config, "MARKETDATA_LAYER", mode)
    _tick()
    assert feed == []
```

Delete the pin in the `feed` fixture of `tests/commands/test_tape_feed_overnight.py` and in the `shared` fixture of
`tests/admin/test_api_v1_tape.py`; delete the key's row in `tests/test_config_v171_keys.py::V171_FIELDS`; in
`tests/conftest.py::_pin_dotenv_settings` the loop over `("DAILY_DELTA_FETCH", "TAPE_SHARED_ENABLED")` (as V280-17 leaves
it) becomes `monkeypatch.setattr(config, "DAILY_DELTA_FETCH", False)`.

Run: `python scripts/dev/testrun.py file tests/test_config_v280_keys.py`
Expected: FAIL on `test_a_removed_switch_is_gone`.

- [ ] **Step 4: Remove the switch from the code**

`swingbot/commands/scanning/loops.py::tape_feed`:

```python
    if not (config.MARKETDATA_LAYER == "on"
            and _tape_feed_due(dt.datetime.now(dt.timezone.utc))):
        return
```

`swingbot/admin/api_v1/market.py`:

```python
def _tape_shared() -> bool:
    from swingbot import config
    return config.MARKETDATA_LAYER == "on"
```

`frontend/src/app/api/models.ts`, the comment on `is_proxy`: `Absent when the` / `server's TAPE_SHARED_ENABLED is off.`
becomes

```ts
   *  an ETF price must never be read as an index level. Always false while
   *  the server's shared market-data layer is off. */
```

`swingbot/config.py`: delete the whole `Field("TAPE_SHARED_ENABLED", …)` call.

`.env.example`: delete `TAPE_SHARED_ENABLED=true` and, in the `# Production: count since …` comment,
`; TAPE_SHARED_ENABLED on since 2026-11-03`. In V280-8's comment `# All four default on since v280, like production.`
the word `four` becomes `three`.

- [ ] **Step 5: Documentation**

- `docs/claude/architecture.md` § Shared market-data layer: ``, `PLAN_REBUILD_ENABLED`, `TAPE_SHARED_ENABLED`; each off`` →
  ``, `PLAN_REBUILD_ENABLED`; each off``. `AGENTS.md` does not name the key.
- `docs/claude/known-traps.md`, V280-8's section "Eight fetch and posting switches default on, the test suite pins them
  off (v280)": take the key out of the list and lower the heading's number by one (`Seven`, if no removal before this
  one was in that list).
- `docs/deploy/DEPLOY_HETZNER.md` § v171 market-data layer rollout: the key's row is history and stays; append
  `; switch removed in v280 (V280-22)` to its last cell. In "Rollback order" change `(1) a flag off with` to
  `(1) a flag of this table that still exists off with`.
- same file, § Settings removed by v280, one row:

```markdown
| `TAPE_SHARED_ENABLED` | `true` | V280-22 |
```

- [ ] **Step 6: Run the tests and the leftover check**

```bash
python scripts/dev/testrun.py file tests/commands/test_stream_tape_parity.py
python scripts/dev/testrun.py file tests/commands/test_tape_feed_loop.py
python scripts/dev/testrun.py file tests/commands/test_tape_feed_overnight.py
python scripts/dev/testrun.py file tests/admin/test_api_v1_tape.py
python scripts/dev/testrun.py file tests/admin_perf/test_production_mode_goldens.py
python scripts/dev/testrun.py file tests/test_config_v171_keys.py
python scripts/dev/testrun.py file tests/test_config_v280_keys.py
python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py
python scripts/dev/testrun.py file tests/dev/test_parity_helper.py
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
python scripts/dev/complexity_gate.py
git status --short
git grep -n "TAPE_SHARED_ENABLED" -- . ':!docs/superpowers'
```

Expected: `0 failed` everywhere; the gate passes; no golden and no parity test in `git status`. The grep hits two lines
of `DEPLOY_HETZNER.md` (the v171 history row and the v280 row), `tests/test_config_v280_keys.py`, `tests/parity.py` and
the `GUARDS` of `tests/commands/test_stream_tape_parity.py`. The TypeScript change is a comment: no frontend run.

- [ ] **Step 7: Commit**

```bash
git add swingbot/config.py .env.example swingbot/commands/scanning/loops.py swingbot/admin/api_v1/market.py frontend/src/app/api/models.ts tests/conftest.py tests/admin/test_api_v1_tape.py tests/commands/test_tape_feed_loop.py tests/commands/test_tape_feed_overnight.py tests/test_config_v171_keys.py tests/test_config_v280_keys.py docs/claude/architecture.md docs/claude/known-traps.md docs/deploy/DEPLOY_HETZNER.md
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): the tape is shared whenever the layer is on; TAPE_SHARED_ENABLED removed (V280-22)"
```

### Task V280-23: Remove `PLAN_REBUILD_ENABLED`

**Model:** sonnet — small edits on the last step before an alert posts; the parity goldens decide whether they are right.

**Files:**
- Modify: `swingbot/config.py`, `.env.example`
- Modify: `swingbot/core/scanning/requote.py` (`Requote`), `swingbot/core/scanning/scan_run.py` (`_stamp_persist_age`, `_trade_quote`, `_rebuild_stats`)
- Modify: `tests/conftest.py`, `tests/scanning/test_requote.py`, `test_requote_stale.py`, `test_requote_per_ticker.py`, `test_scan_rebuild_wiring.py`, `test_short_lane_rebuild.py`, `test_stale_label_after_refetch.py`, `test_requote_seam.py` (V280-17), `test_early_post_scan.py`, `test_kill_split.py` (all in `tests/scanning/`), `tests/test_config_v171_keys.py`, `tests/test_config_v280_keys.py`, `tests/.audit-keep.toml`, `docs/superpowers/results/2026-12-07-v268-protected-inventory.json`
- Modify: `docs/claude/architecture.md`, `docs/claude/known-traps.md`, `docs/deploy/DEPLOY_HETZNER.md`

**Interfaces:**
- Consumes (V280-17): `tests/conftest.py` pins the switch on; the autouse fixture `_no_requote` patches
  `requote._wants_quote` to `False`, so items pass through unquoted; the marker `real_requote` opts out. Consumes
  (V280-9b, V280-12): `tests/scanning/test_plan_engine_parity.py`, `test_posting_parity.py` and their goldens.
- Produces: `Requote` has no `enabled`. `_stamp_persist_age(plan_v2, requote)`, `_trade_quote(requote, ticker)` and
  `_rebuild_stats(requotes)` test `requote is None` only.

`_no_requote` and the marker outlive the switch: they keep the scan tests off the quote path. Only the pin
goes. A failed quote never blocks an alert before or after this task: the plan keeps the scan's price, marked
unconfirmed.

- [ ] **Step 1: Eligibility gate**

`requote.py`'s two functions are methods, so git's `:def name(` form fails with `no match`; use the ranges:

```bash
ls docs/superpowers/plans/implemented/2026-10-16-v171-shared-market-data-fetch_0-index.md
grep -n "PLAN_REBUILD_ENABLED" docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
git log -s --since="21 days ago" --format="%h %cs %s" -L '/def iter_fresh(/,/def age_at_persist(/:swingbot/core/scanning/requote.py'
git log -s --since="21 days ago" --format="%h %cs %s" -L '/^class Requote/,/def _fetch(/:swingbot/core/scanning/requote.py'
git log -s --since="21 days ago" --format="%h %cs %s" -L ":def rebuild_before_post(:swingbot/core/planning/rebuild.py"
```

Open when: the plan file is listed; the read-back row says `true`, no rollback in 14 days, read-back at most 3 days old
(otherwise repeat it first); and the newest commit that is not v280's was deployed at least 14 days ago. Its release is
the first line of `git log --reverse --format="%h %cs %s" --grep="^release(bot)" <commit>..main`; its deploy time is in
the read-back's deploy list. On 2026-12-29 the newest was `64b7e6bb6` (12-11, v263).
Closed: write the `Skipped removals` line and stop.

- [ ] **Step 2: The parity net is green before the edit**

```bash
python scripts/dev/testrun.py file tests/scanning/test_plan_engine_parity.py
python scripts/dev/testrun.py file tests/scanning/test_posting_parity.py
git grep -nE "PLAN_REBUILD_ENABLED|requote\.enabled|r\.enabled" -- swingbot scripts bot.py admin_ui.py
```

Expected: `0 failed` twice. The grep shows `config.py`, one line in `requote.py` and three in `scan_run.py`. Another
reader: stop, `BLOCKED`.

- [ ] **Step 3: Change the tests**

`tests/test_config_v280_keys.py`: delete the key's row in `V280_DEFAULTS` and add the key to `REMOVED` (V280-22 made
it). If V280-22 was skipped, add both now:

```python
#: Switches v280 removed. A removal task moves its key here from V280_DEFAULTS.
REMOVED = ("PLAN_REBUILD_ENABLED",)


@pytest.mark.parametrize("key", REMOVED)
def test_a_removed_switch_is_gone(key):
    assert key not in {f.key for f in config.FIELDS}
    assert not hasattr(config, key)
```

`tests/scanning/test_scan_rebuild_wiring.py`:

- `_FakeRequote`: delete `enabled = True`.
- `test_persist_stamps_the_age_only_with_a_live_requote` becomes

```python
def test_persist_stamps_the_age_only_with_a_requote(monkeypatch):
    monkeypatch.setattr(scan_run, "PlanStore", _Store)
    monkeypatch.setattr(scan_run, "log_plan_armed", lambda p: None)
    plan = _plan()
    scan_run._persist_plan_v2(plan, (), _FakeRequote(age=2.25))
    assert plan.quote_age_s == 2.25
    other = _plan(plan_id="p2")
    scan_run._persist_plan_v2(other)
    assert other.quote_age_s is None
```

- in `test_trade_quote_and_rebuild_stats` the three lines about `off` become

```python
    assert scan_run._rebuild_stats(None) == {} and scan_run._rebuild_stats([]) == {}
```

- delete `test_flag_off_scan_is_todays_path`; `_scan_env(monkeypatch, *, rebuild_on: bool)` becomes
  `_scan_env(monkeypatch)` without its pin. Its other callers lose the argument too: `git grep -n "rebuild_on" -- tests`
  must end empty (`test_main_scan_posts_only_the_rebuilt_plan`, the `early` fixture of `test_early_post_scan.py`,
  `test_kill_split.py::test_the_scan_engages_from_the_split_inputs`).

`tests/scanning/test_requote_seam.py::test_by_default_every_item_passes_through_unquoted`: delete the line
`assert config.PLAN_REBUILD_ENABLED is True and rq.enabled` and the now unused `config` import.

`tests/scanning/test_requote_per_ticker.py::test_rebuild_stats_sums_a_list_and_keeps_the_single_shape` becomes

```python
def test_rebuild_stats_sums_a_list_and_keeps_the_single_shape():
    one = _FakeRequote()
    assert scan_run._rebuild_stats(one) == {"rebuild": {"kept": 1, "dropped": 0, "misses": 0}}
    assert scan_run._rebuild_stats([one, _FakeRequote()]) == {
        "rebuild": {"kept": 2, "dropped": 0, "misses": 0}}
    assert scan_run._rebuild_stats([]) == {}
```

Delete the tests of the retired branch: `test_requote.py::test_flag_off_yields_everything_untouched_with_no_fetch`,
`test_requote_stale.py::test_flag_off_still_fetches_nothing`,
`test_short_lane_rebuild.py::test_build_alerts_flag_off_is_todays_loop`. In `tests/.audit-keep.toml` delete the entries
of `test_flag_off_scan_is_todays_path` and `test_build_alerts_flag_off_is_todays_loop`, and the rows of the same two tests
in `docs/superpowers/results/2026-12-07-v268-protected-inventory.json`. `tests/dev/test_audit_inventory.py` fails on a row
whose test is gone. Both guards are retired with the rebuild-off mode, not moved: no live test proves "off equals the old
loop", so a `[renamed]` entry would be false. Edit by hand; `test_audit.py inventory --write` would rewrite the whole
list. `generated` and `marker_count` stay.

What the first of them also proved, that an item which cannot alert is passed on without a quote, is kept by
`test_one_batched_fetch_for_the_alerting_symbols_only`.

Delete every remaining pin: the `on` / `_limits` fixtures of `test_requote.py`, `test_requote_stale.py` and
`test_stale_label_after_refetch.py`, one line in `test_short_lane_rebuild.py`, V280-17's pin in `tests/conftest.py` (its
comment becomes `# The pre-post rebuild runs in every test; `_no_requote` below keeps it off the network.`), and the key's row in `tests/test_config_v171_keys.py::V171_FIELDS`.

Run: `git grep -n "PLAN_REBUILD_ENABLED" -- tests`
Expected: `tests/test_config_v280_keys.py`, `tests/parity.py`, and the `GUARDS` of `tests/scanning/parity_scan.py` and
`tests/scanning/test_posting_parity.py`.

Run: `python scripts/dev/testrun.py file tests/test_config_v280_keys.py`, then
`python scripts/dev/testrun.py file tests/scanning/test_scan_rebuild_wiring.py`
Expected: FAIL on `test_a_removed_switch_is_gone`, and on the `_FakeRequote` tests (`no attribute 'enabled'`).

- [ ] **Step 4: Remove the switch from the code**

`swingbot/core/scanning/requote.py`: the class docstring becomes
`"""Re-quote and rebuild alerting items. May be iterated again."""`; delete
`self.enabled = bool(config.PLAN_REBUILD_ENABLED)`; `config` stays imported (`QUOTE_MAX_AGE_REQUOTE_S`). `iter_fresh`
starts

```python
        """Yield the items to post, each rebuilt at its fresh price; a dropped
        item is logged and never yielded."""
        self._requoted.clear()          # v263: the re-quote guard is per pass
```

`swingbot/core/scanning/scan_run.py`:

```python
def _stamp_persist_age(plan_v2, requote) -> None:
    """v171 D5: the 5 s clock ends here, at the plan write."""
    if requote is None:
        return
    plan_v2.quote_age_s = requote.age_at_persist(plan_v2.ticker)


def _trade_quote(requote, ticker: str) -> dict | None:
    """The trade record's `quote` dict, or None without a rebuilt price."""
    if requote is None:
        return None
    price = requote.price_for(ticker)
    if price is None:
        return None
    return rebuild.quote_record(price, requote.age_at_persist(ticker))
```

```python
def _rebuild_stats(requotes) -> dict:
    """The scan telemetry's `rebuild` block; v263: summed over the per-ticker
    Requotes of an early scan."""
    group = requotes if isinstance(requotes, list) else [requotes]
    live = [r for r in group if r is not None]
    if not live:
        return {}
    return {"rebuild": sum_stats(r.stats() for r in live)}
```

`swingbot/config.py`: delete the whole `Field("PLAN_REBUILD_ENABLED", …)` call.

`.env.example`: delete `PLAN_REBUILD_ENABLED=true` and, in the `# Production: count since …` comment,
`; PLAN_REBUILD_ENABLED on since 2026-10-31`. In V280-8's comment above the block the number of switches drops by one
(`# Both default on since v280, like production.` when V280-22 ran).

- [ ] **Step 5: Documentation**

- `docs/claude/architecture.md` § Shared market-data layer: take ``, `PLAN_REBUILD_ENABLED` `` out of the `Flags:` list.
  `AGENTS.md` does not name the key.
- `docs/claude/known-traps.md`, V280-8's section "… fetch and posting switches default on, the test suite pins them off
  (v280)": take the key out of the list and lower the heading's number by one.
- `docs/deploy/DEPLOY_HETZNER.md` § v171 market-data layer rollout: the key's row stays; append
  `; switch removed in v280 (V280-23)` to its last cell. If V280-22 was skipped, also change `(1) a flag off with` in
  "Rollback order" to `(1) a flag of this table that still exists off with`.
- same file, § Settings removed by v280, one row:

```markdown
| `PLAN_REBUILD_ENABLED` | `true` | V280-23 |
```

- [ ] **Step 6: Run the tests and the leftover check**

```bash
python scripts/dev/testrun.py file tests/scanning/test_plan_engine_parity.py
python scripts/dev/testrun.py file tests/scanning/test_no_plan_fallback.py
python scripts/dev/testrun.py file tests/scanning/test_posting_parity.py
python scripts/dev/testrun.py file tests/scanning/test_requote.py
python scripts/dev/testrun.py file tests/scanning/test_requote_stale.py
python scripts/dev/testrun.py file tests/scanning/test_requote_per_ticker.py
python scripts/dev/testrun.py file tests/scanning/test_scan_rebuild_wiring.py
python scripts/dev/testrun.py file tests/scanning/test_short_lane_rebuild.py
python scripts/dev/testrun.py file tests/scanning/test_stale_label_after_refetch.py
python scripts/dev/testrun.py file tests/scanning/test_requote_seam.py
python scripts/dev/testrun.py file tests/scanning/test_early_post_scan.py
python scripts/dev/testrun.py file tests/scanning/test_early_post_scenarios.py
python scripts/dev/testrun.py file tests/scanning/test_kill_split.py
python scripts/dev/testrun.py file tests/test_config_v171_keys.py
python scripts/dev/testrun.py file tests/test_config_v280_keys.py
python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py
python scripts/dev/testrun.py file tests/dev/test_parity_helper.py
python scripts/dev/testrun.py file tests/dev/test_audit_protect.py
python scripts/dev/testrun.py file tests/dev/test_audit_inventory.py
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
python scripts/dev/complexity_gate.py
git status --short
git grep -nE "PLAN_REBUILD_ENABLED|requote\.enabled" -- . ':!docs/superpowers'
```

Expected: `0 failed` everywhere; the gate passes; no golden and no parity test in `git status`. The grep hits two lines
of `DEPLOY_HETZNER.md` (the v171 history row and the v280 row), `tests/test_config_v280_keys.py`, `tests/parity.py` and
the two `GUARDS` of Step 3.

- [ ] **Step 7: Commit**

```bash
git add swingbot/config.py .env.example swingbot/core/scanning/requote.py swingbot/core/scanning/scan_run.py tests/conftest.py tests/scanning tests/test_config_v171_keys.py tests/test_config_v280_keys.py tests/.audit-keep.toml docs/superpowers/results/2026-12-07-v268-protected-inventory.json docs/claude/architecture.md docs/claude/known-traps.md docs/deploy/DEPLOY_HETZNER.md
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): every alert is rebuilt from a last-second quote; PLAN_REBUILD_ENABLED removed (V280-23)"
```
