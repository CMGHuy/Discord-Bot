# v280 — Feature-switch cleanup — Part 7: the plan-engine switch and release A

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-21-v280-feature-switch-cleanup-design.md](../specs/2026-12-21-v280-feature-switch-cleanup-design.md)
**Index:** [2026-12-21-v280-feature-switch-cleanup_0-index.md](2026-12-21-v280-feature-switch-cleanup_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope of this part: the last and largest switch of Group 1 goes, then Group 1 ships. V280-28 makes every reader of
`PLAN_ENGINE_V2` take the live branch and deletes the tests of the retired modes. V280-28b drops the pins that then do
nothing. V280-29 removes the setting and the shadow parity report. V280-30 is release A.

Order: V280-28 → V280-28b → V280-29 → V280-30. The pins must go before the setting: `monkeypatch.setattr` on a name that
no longer exists raises.

Rules for every task here:

- **V280-28's Step 1 is the eligibility gate** for the switch (index § Eligibility gate) and covers V280-28b and V280-29
  too. Closed gate: no edit in any of the three. Add one line under the index's `### Skipped removals`, commit only that
  line, and go on to V280-30; a skipped removal does not block the release:

  ```markdown
  - `PLAN_ENGINE_V2` (V280-28, 28b, 29): check <1|2|3> failed -- <what was found>; earliest <YYYY-MM-DD>.
  ```

- **The parity tests and their goldens run unedited.** They are green before the first edit and green after the last
  one. A red parity test after the edit means the code is wrong. `git status --short` shows no golden, no
  `test_*parity*.py` of parts 2 and 3 and no `test_no_plan_fallback.py`.
- **Every `plan is None` / `plan_v2 is None` fallback stays.** An item without a v2 plan is no longer "the legacy
  engine"; it is an item whose build failed. A confirmed price drops it, an unconfirmed one posts the scenario's own
  numbers. Both halves are today's behaviour and are pinned by V280-10.
- **Code is quoted as of 2026-12-29.** v281 and parts 1 to 6 land first, so find every anchor by its text. When a quoted
  line differs only by one of their edits, keep their text and take out the switch.
- **Production's `.env` keeps the key.** No task edits it. The loader ignores a key that is not in the schema.
- **`tests/parity.py` keeps its row** and the `GUARDS` tuples of the parity tests stay, so the closing grep hits them.
- **Database.** Files under `tests/planning/`, `tests/scanning/`, `tests/commands/`, `tests/tracking/` and
  `tests/admin*/` use the shared `swing-db` container. Run `/replicate-prod-db` once per session first and run one
  pytest process at a time per checkout. Never create a container, never print a database URL.

# Phase 15 — The plan engine has no switch

### Task V280-28: Collapse the `PLAN_ENGINE_V2` read sites

**Model:** opus — fourteen branches on the path that prices, sizes and posts an alert; the failed-build fallback beside them must survive.

**Files:**
- Modify: `swingbot/core/scanning/analyze.py` (`attach_plan_v2`), `plan_table.py`, `alert_embeds.py` (`build_simple_alert`, `_legacy_simple_alert`), `qualify.py` (`_attach_plan`), `scan_run.py` (`_issue_blocked`, `_attach_merged_plan`, `_early_order`, `_alert_explanation`, `_live_plan`, `_record_paper_trade`), `short_run.py` (`_log_trade`, `_alert_for`), `outlook_run.py` (`_blocker`)
- Modify: `swingbot/core/infra/notifier.py` (`_clamped_stop_figures`), `swingbot/core/planning/rebuild.py` (`_rejection`), `swingbot/commands/scanning/loops.py` (one docstring)
- Modify: `tests/scanning/test_cutover.py`, `test_engine_v2_plans.py`, `test_simple_alerts.py`, `test_outlook_run.py`, `test_v267_issue_rejection.py`, `test_embeds_v3.py`, `test_intraday_alert_lines.py` (all in `tests/scanning/`), `tests/planning/test_rebuild.py`, `tests/regime/test_regime_embeds.py`

**Interfaces:**
- Consumes (V280-9b, V280-10, V280-12): `tests/scanning/test_plan_engine_parity.py`, `test_no_plan_fallback.py`,
  `test_posting_parity.py` and their goldens. Consumes (V280-16): the table "Left for V280-28" and
  `tests.helpers.no_v2_plan`.
- Produces: no reader of `config.PLAN_ENGINE_V2` under `swingbot/` except `scan_params.py`; `scan_run._live_plan` is
  gone. The setting still exists, so the `"on"` pins of about 45 test files stay valid until V280-28b.

- [ ] **Step 1: Eligibility gate**

```bash
ls docs/superpowers/plans/implemented/2026-07-11-v2-unified-plan-engine.md
grep -n "PLAN_ENGINE_V2" docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
g() { echo "== $1"; git log -s --since="21 days ago" --format="%h %cs %s" -L ":def $1(:swingbot/core/$2"; }
g attach_plan_v2 scanning/analyze.py
for f in _issue_blocked _attach_merged_plan _live_plan; do g $f scanning/scan_run.py; done
for f in _alert_for _log_trade; do g $f scanning/short_run.py; done
g _rejection planning/rebuild.py
g plan_numbers_for_display scanning/plan_table.py
```

Open when: the plan file is listed; the read-back row says `on`, no rollback in 14 days, and the read-back is at most 3
days old (otherwise repeat V280-1's read-only read-back first); and the newest commit that is not v280's was deployed at
least 14 days ago. Its release is the first line of
`git log --reverse --format="%h %cs %s" --grep="^release(bot)" <commit>..main`; its deploy time is in the read-back's
deploy list. On 2026-12-29 the newest were `774552893` (`_issue_blocked`) and `d54cca15c` (`_alert_for`), both 12-13,
on `main` since 12-15. v281 edits `scan_run.py`: if one of its commits shows up here, its deploy starts the 14 days.
Closed: write the `Skipped removals` line and go to V280-30.

- [ ] **Step 2: The parity net is green before the edit**

```bash
python scripts/dev/testrun.py file tests/scanning/test_plan_engine_parity.py
python scripts/dev/testrun.py file tests/scanning/test_no_plan_fallback.py
python scripts/dev/testrun.py file tests/scanning/test_posting_parity.py
git grep -n "PLAN_ENGINE_V2" -- swingbot scripts bot.py admin_ui.py
```

Expected: `0 failed` three times. The grep shows the sites of Step 4, comments and docstrings, `config.py`,
`scan_params.py`, `reachability.py` and `live_switches.py`. Another reader: stop, `BLOCKED`.

- [ ] **Step 3: Change the tests**

Delete these tests; the retired mode is all they prove. None has a row in `tests/.audit-keep.toml` or in
`docs/superpowers/results/2026-12-07-v268-protected-inventory.json`:

| File | Test |
|---|---|
| `tests/scanning/test_engine_v2_plans.py` | `test_flag_off_attaches_nothing`, `test_shadow_mode_keeps_the_legacy_alert_when_v2_rejects` |
| `tests/scanning/test_simple_alerts.py` | `test_simple_alert_prices_follow_the_same_cutover_as_the_full_embed` with its `parametrize`, and the unused import `embeds as embeds_mod` |
| `tests/scanning/test_outlook_run.py` | `test_the_v2_engine_must_be_on` |
| `tests/scanning/test_v267_issue_rejection.py` | `test_the_gate_is_off_unless_the_v2_engine_is_on` |
| `tests/planning/test_rebuild.py` | `test_legacy_mode_keeps_and_stamps_the_scenario` |
| `tests/scanning/test_cutover.py` | `test_flag_shadow_display_numbers_stay_legacy` |

Their live counterparts stay: `test_v2_ticket_quotes_the_plans_own_levels`,
`test_a_plan_that_cannot_clear_min_rr_never_reaches_scan_items`, `test_a_snapshot_or_planless_item_is_never_gated`,
`test_a_builder_failure_in_on_mode_never_posts_legacy_numbers`, `test_no_plan_falls_back_to_legacy`.

Four parametrized tests lose their `"shadow"` case. In both files drop the `@pytest.mark.parametrize("engine", ["on", "shadow"])`
line, the `engine` argument and the `monkeypatch.setattr(config, "PLAN_ENGINE_V2", engine)` line. Nothing else changes:

- `tests/regime/test_regime_embeds.py`: `test_the_simple_alert_ends_with_the_line_on_both_branches` becomes
  `test_the_simple_alert_ends_with_the_line(state, action, direction, line)`;
  `test_without_a_line_every_builder_is_byte_identical_to_pre_v239(monkeypatch, tmp_path, ctx)` **keeps its name**.
- `tests/scanning/test_intraday_alert_lines.py`: `test_the_simple_alert_ends_with_the_field_on_both_branches` becomes
  `test_the_simple_alert_ends_with_the_field(stamp, direction, value)`;
  `test_without_a_stamp_every_builder_is_byte_identical_to_pre_v259(monkeypatch, tmp_path, ctx)` **keeps its name**.

The two that keep their names are protected (`.audit-keep.toml` and the inventory name them without a case), and their
guard is still proven by the live case, so no row changes. The two renamed ones have no row.

`tests/scanning/test_embeds_v3.py::test_a_clamped_stop_reads_the_same_in_the_simple_channel` called the scenario's
mirror with an item that has a v2 plan. That can no longer happen. Its body after `item = _clamped_item()` becomes the
lines below, and the unused import of `alert_embeds` goes:

```python
    text = _all_embed_text(build_simple_alert(item))
    assert "96.00" not in text and "4.0%" not in text and "2.5R" not in text
    assert "98.25" in text
```

`tests/scanning/test_cutover.py`: rename `test_flag_on_display_numbers_come_from_plan` to
`test_display_numbers_come_from_the_plan`, and add at the end (V280-29 deletes this test again with the setting):

```python
def test_only_scan_params_still_reads_the_engine_switch():
    """v280: every alert, trade and rebuild takes the live branch."""
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[2] / "swingbot"
    readers = {p.relative_to(root).as_posix() for p in root.rglob("*.py")
               if "config.PLAN_ENGINE_V2" in p.read_text(encoding="utf-8")}
    assert readers == {"scan_params.py"}
```

Run: `python scripts/dev/testrun.py file tests/scanning/test_cutover.py`
Expected: FAIL; the set also holds `analyze.py`, `plan_table.py`, `alert_embeds.py`, `qualify.py`, `scan_run.py`,
`short_run.py`, `outlook_run.py`, `notifier.py` and `rebuild.py`.

- [ ] **Step 4: Take the live branch at every site**

`swingbot/core/scanning/analyze.py::attach_plan_v2`: delete `if config.PLAN_ENGINE_V2 == "off":` and its `return`. The
docstring's first paragraph becomes

```python
    """Construct the v2 plan for a qualifying scan item.
    A construction failure must NEVER break the scan: it is logged and leaves
    item.plan_v2 at None (rebuild._rejection and plan_numbers_for_display decide
    what happens to such an item).
```

`swingbot/core/scanning/plan_table.py`: the import `from swingbot import config` goes (no other use in the file), and in
the module docstring the last sentence becomes `` `plan_numbers_for_display` decides which prices every channel shows. ``

```python
def plan_numbers_for_display(plan, legacy: dict) -> dict:
    """Which numbers embeds, charts and trade logging show: the v2 plan's, or
    the scenario's own when the plan could not be built."""
    if plan is None:
        return dict(legacy)
```

In `stop_figures_for_display` the condition becomes

```python
    if plan is None or not v2_stop_was_moved(scenario, entry, stop):
```

`swingbot/core/scanning/alert_embeds.py::build_simple_alert`:

```python
    """Build the execution-feed ticket for a v2 plan, else the scenario's mirror."""
    plan_v2 = _v2_plan(item)
    if plan_v2 is not None:
```

`_legacy_simple_alert` now only ever sees an item without a v2 plan, so what it did for one is dead. Four edits; the
rendered bytes for such an item do not change:

- the docstring's last paragraph ("Prices come from …") becomes

```python
    Only an item without a v2 plan (its build failed) gets here; one with a plan
    gets the ticket. Prices still go through plan_numbers_for_display(), the
    funnel of the full embed, so the two channels never quote different numbers
    for one signal.
    """
```

- `plan_v2 = _v2_plan(item)` goes, and the two calls pass `None`: `plan_numbers_for_display(None, {…})` and
  `stop_figures_for_display(None, nums, plan)`;
- the branch `elif plan_v2 is not None:` with its comment and the `TP2 **trail**` line goes;
- `apply_chrome(…)` gets `plan_id=None`.

In `build_embed`'s comment, `behind the established legacy/v2 cutover funnel` becomes `behind the one price funnel`. The
`# v239: both branches` and `# v259: both branches` comments stay true.

`swingbot/core/scanning/qualify.py`: the module docstring says `Config knobs (RS_GATE, RS_LAGGARD_PERCENTILE) are read`;
`_attach_plan` ends with

```python
    return not getattr(item, "plan_v2_rejected", None)
```

`swingbot/core/scanning/scan_run.py`:

- `_issue_blocked`: the last docstring sentence becomes `Only an item that would store a v2 plan is gated: a !check
  snapshot and an item whose plan could not be built keep the flag-only labels.` The check becomes

```python
    if not getattr(item, "paper_logged", False) or plan_v2 is None:
        return False
```

- `_attach_merged_plan`: `if getattr(item, "plan_v2_rejected", None):`, the body unchanged.
- `_early_order`: `return ap.sink is not None and item.plan_v2 is not None`.
- `_alert_explanation`: `plan=item.plan_v2,`; its comment about "shadow" mode goes.
- Delete `_live_plan`. In `_record_paper_trade` its call becomes

```python
    # None when the build failed: the trade then logs without plan_id or
    # pedigree (tier/badge/quality/source).
    plan_v2 = item.plan_v2
```

- in `_build_alert` the comment "The cutover funnel (Task 89): …" becomes

```python
    # The price funnel (Task 89): every consumer below -- trade log,
    # chart, embed table -- shows the same numbers, the plan's or the
    # scenario's, decided in exactly one place.
```

`swingbot/core/scanning/short_run.py`: `_log_trade` starts with `plan_v2 = item.plan_v2`; `_alert_for` passes
`plan=item.plan_v2)` to `build_explanation`.

`swingbot/core/scanning/outlook_run.py`:

```python
def _blocker(result: OutlookResult) -> str | None:
    if result.bar_date is None:
        return "no NYSE session on or before the run date in the calendar"
    return None
```

`swingbot/core/infra/notifier.py::_clamped_stop_figures`:

```python
    if plan_v2 is None or not v2_stop_was_moved(plan, nums["entry"], nums["stop_loss"]):
        return None
```

`swingbot/core/planning/rebuild.py`:

```python
def _rejection(item: Any) -> str | None:
    """A rebuild never posts the scenario's own, un-gated numbers."""
    if item.plan_v2_rejected:
        return item.plan_v2_rejected
    return "no_plan" if item.plan_v2 is None else None
```

`swingbot/commands/scanning/loops.py`, the `trade_monitor` docstring: `which is every trade once PLAN_ENGINE_V2 is` /
`on. With` becomes `which is every trade whose plan could be` / `built. With`.

- [ ] **Step 5: Run the parity net, then the files of the changed code**

```bash
python scripts/dev/testrun.py file tests/scanning/test_plan_engine_parity.py
python scripts/dev/testrun.py file tests/scanning/test_no_plan_fallback.py
python scripts/dev/testrun.py file tests/scanning/test_posting_parity.py
python -m pytest -q tests/scanning/test_cutover.py tests/scanning/test_engine_v2_plans.py tests/scanning/test_simple_alerts.py tests/scanning/test_embeds_v3.py tests/scanning/test_intraday_alert_lines.py tests/scanning/test_v267_issue_rejection.py tests/scanning/test_outlook_run.py tests/scanning/test_notifier_clamped_stop.py tests/scanning/test_short_lane_scan.py tests/scanning/test_short_lane_rebuild.py tests/scanning/test_short_qualify.py tests/scanning/test_short_alert_parity.py tests/scanning/test_build_alert.py tests/scanning/test_build_alert_checks.py tests/scanning/test_early_post_scan.py tests/planning/test_rebuild.py tests/regime/test_regime_embeds.py tests/commands/test_outlook_loops.py
python scripts/dev/testrun.py file tests/dev/test_audit_inventory.py
python scripts/dev/testrun.py file tests/dev/test_audit_protect.py
python scripts/dev/complexity_gate.py
git status --short
git grep -n "PLAN_ENGINE_V2\|_live_plan" -- swingbot
```

Expected: `0 failed` everywhere, no skip for an unreachable database; the gate passes (`--update` only if it reports an
improved entry). `git status` lists no golden, no parity test and not `test_no_plan_fallback.py`. The grep hits only
`config.py` (3), `scan_params.py` (1), `reachability.py` (1) and `live_switches.py` (1).

A red `test_no_plan_fallback.py` means a `None` check went out with the switch: put the check back, never the switch.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning swingbot/core/infra/notifier.py swingbot/core/planning/rebuild.py swingbot/commands/scanning/loops.py tests/scanning tests/planning/test_rebuild.py tests/regime/test_regime_embeds.py
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): every reader of PLAN_ENGINE_V2 takes the live branch; shadow and off tests deleted (V280-28)"
```

### Task V280-28b: Drop the plan-engine pins that no longer do anything

**Model:** sonnet — a scripted sweep of about 48 test files with an exact list of what is left by hand.

**Files:**
- Modify: every test file with a `PLAN_ENGINE_V2` pin (`git grep`; on 2026-12-29 the 45 files of the table in Step 2 plus three with a pin inside a list), `tests/helpers.py`, `tests/commands/test_trade_monitor_task.py` (docstring)
- No file under `swingbot/`.

**Interfaces:**
- Consumes (V280-28): nothing under `swingbot/` but `scan_params.py` reads the setting, so an `"on"` pin changes nothing.
- Produces: no test sets `config.PLAN_ENGINE_V2`, which V280-29 needs. `tests.helpers.no_v2_plan(monkeypatch) -> None`
  keeps its name and signature and only patches `analyze.attach_plan_v2`.

No assertion changes in this task. A test that turns red here was not about the pin: stop and report it.

- [ ] **Step 1: List the pins, and prove that all of them say `"on"`**

```bash
git grep -nE "PLAN_ENGINE_V2['\"]" -- tests
git grep -nE "PLAN_ENGINE_V2['\"], ['\"](off|shadow)|PLAN_ENGINE_V2['\"], [a-z]" -- tests
```

Expected of the second command: only the two rows of `tests/admin/test_guide_switches.py` (V280-29 edits that file).
Any other hit is a test of a retired mode that V280-28 missed: treat it by the rule of V280-16's table first.

- [ ] **Step 2: Run the sweep**

Save this script to the session scratchpad as `drop_engine_pins.py` (never committed) and run it from the checkout's
root. It deletes the pin lines, drops a `monkeypatch` parameter that only the pin used, and drops the `config` import of a
file that no longer names `config`:

```python
"""Drop the inert PLAN_ENGINE_V2 pins and what only they needed. Prints one line per file."""
import ast
import pathlib
import re

PIN = re.compile(r'^ *(?:monkeypatch|mp)\.setattr\(config, "PLAN_ENGINE_V2", "on"\)\r?\n', re.M)
IMPORT = re.compile(r"^ *(?:import swingbot\.config as config|from swingbot import config)\r?\n", re.M)


def unused_monkeypatch(tree):
    """Functions that take `monkeypatch` and never name it."""
    return {f.name for f in ast.walk(tree) if isinstance(f, ast.FunctionDef)
            and "monkeypatch" in [a.arg for a in f.args.args]
            and not any(isinstance(n, ast.Name) and n.id == "monkeypatch" for n in ast.walk(f))}


for path in sorted(pathlib.Path("tests").rglob("*.py")):
    raw = path.read_bytes().decode("utf-8")
    text, pins = PIN.subn("", raw)
    if not pins:
        continue
    was_unused = unused_monkeypatch(ast.parse(raw))
    params = sorted(unused_monkeypatch(ast.parse(text)) - was_unused)
    for name in params:
        text = re.sub(rf"(def {name}\()monkeypatch(?:, )?|(def {name}\([^)]*?), monkeypatch\b",
                      lambda m: m.group(1) or m.group(2), text)
    names = {n.id for n in ast.walk(ast.parse(text)) if isinstance(n, ast.Name)}
    imports = 0
    if "config" not in names:
        text, imports = IMPORT.subn("", text)
    path.write_bytes(text.encode("utf-8"))
    print(f"{path.as_posix()}: pins {pins}, parameters {len(params)}, imports {imports}")
```

What a prototype run printed on 2026-12-29 (files with one pin, no parameter and no import are summed up in the last
row; parts 5 and 6 may move a count):

| File | Pins | Parameters | Imports |
|---|---|---|---|
| `tests/helpers.py` | 1 | 0 | 1 |
| `tests/planning/test_issued_at_source.py` | 1 | 0 | 1 |
| `tests/planning/test_rebuild.py` | 5 | 5 | 0 |
| `tests/regime/test_regime_embeds.py` | 1 | 0 | 1 |
| `tests/regime/test_regime_stamp.py` | 1 | 0 | 1 |
| `tests/scanning/test_cutover.py` | 2 | 2 | 1 |
| `tests/scanning/test_decision_debug_logs.py` | 2 | 0 | 1 |
| `tests/scanning/test_embed_quote_line.py` | 4 | 2 | 0 |
| `tests/scanning/test_embeds_v3.py` | 21 | 21 | 0 |
| `tests/scanning/test_engine_v2_plans.py` | 19 | 5 | 0 |
| `tests/scanning/test_gate_rejection_hooks.py` | 3 | 0 | 0 |
| `tests/scanning/test_intraday_alert_lines.py` | 2 | 0 | 1 |
| `tests/scanning/test_live_context_stamp.py` | 1 | 0 | 1 |
| `tests/scanning/test_notifier_clamped_stop.py` | 3 | 3 | 1 |
| `tests/scanning/test_outlook_run.py` | 3 | 0 | 0 |
| `tests/scanning/test_short_funnel.py` | 2 | 0 | 0 |
| `tests/scanning/test_simple_alerts.py` | 6 | 6 | 0 |
| `tests/scanning/test_trigger_distance_price.py` | 1 | 0 | 1 |
| `tests/tracking/test_log_trade_confidence_points.py` | 2 | 0 | 0 |
| 26 more files under `tests/backtesting/`, `commands/`, `planning/`, `presentation/`, `regime/`, `scanning/`, `tracking/` | 1 each | 0 | 0 |

- [ ] **Step 3: What the script does not reach**

- Pins inside a list of settings: take out the entry, keep the rest.
  `tests/scanning/test_attach_atr_band.py`: `[("PLAN_ENGINE_V2", "on"), ("CLAMP_STOP_TO_HARD_CAP", True),` starts with
  `[("CLAMP_STOP_TO_HARD_CAP", True),`. `tests/scanning/test_build_alert.py`: `{"PLAN_ENGINE_V2": "on", "DECISION_CHART_ENABLED": False,`
  starts with `{"DECISION_CHART_ENABLED": False,`. `tests/scanning/test_short_funnel.py`:
  `(("PLAN_ENGINE_V2", "on"), ("MIN_REWARD_PCT", 0.5),` starts with `(("MIN_REWARD_PCT", 0.5),`.
- `tests/scanning/test_days_to_earnings_stamp.py`: a function-level `import swingbot.config as config` (above the
  removed pin) is now unused; another function of the file still imports its own. Delete the unused one.
- `tests/helpers.py::no_v2_plan`: in the docstring `The engine stays on; ``item.plan_v2`` keeps` becomes
  `` ``item.plan_v2`` keeps ``. The function ends as

```python
    from swingbot.core.scanning import analyze

    monkeypatch.setattr(analyze, "attach_plan_v2", lambda item, *args, **kwargs: None)
```

- Names and text that still speak of a mode:

| File | Old | New |
|---|---|---|
| `tests/planning/test_rebuild.py` | `test_a_builder_failure_in_on_mode_never_posts_legacy_numbers` | `test_a_builder_failure_never_posts_the_scenarios_numbers` |
| `tests/scanning/test_engine_v2_plans.py`, assertion message | `"PLAN_ENGINE_V2='on': an item whose plan_v2 was rejected for "` | `"an item whose plan_v2 was rejected for "` |
| `tests/scanning/test_simple_alerts.py`, module docstring | `quotes the SAME prices as the full embed's trade-plan table under both` / `PLAN_ENGINE_V2 settings -- the two channels` | `quotes the SAME prices as the full embed's trade-plan table, with and` / `without a v2 plan -- the two channels` |
| `tests/commands/test_trade_monitor_task.py`, module docstring | `which is every trade now` / `that PLAN_ENGINE_V2 is on. Combined` | `which is every trade` / `with a v2 plan. Combined` |

The renamed test has no row in `tests/.audit-keep.toml` or the protected inventory.

- [ ] **Step 4: Check that only pins went**

```bash
git grep -nE "PLAN_ENGINE_V2" -- tests
git diff -U0 -- tests | grep -E "^-" | grep -vE "^---|PLAN_ENGINE_V2|import swingbot.config as config|from swingbot import config|def test_"
python -m py_compile $(git diff --name-only -- tests)
```

Expected of the first command: `tests/admin/test_guide_switches.py`, `tests/admin/test_guide_chapter_text.py`,
`tests/infra/test_config_flags.py`, `tests/test_config_fvg_mode.py`, `tests/scanning/test_cutover.py` (V280-28's pin),
`tests/parity.py` and the `GUARDS` of `tests/scanning/parity_scan.py` and `tests/scanning/test_posting_parity.py`. The
second prints only the lines Step 3 names (the docstring lines and the `no_v2_plan` docstring line). An `assert` in that
output is a mistake.

- [ ] **Step 5: Run every changed file**

```bash
python -m pytest -q $(git diff --name-only -- tests | grep "/test_") tests/analysis_cache tests/scanning/test_short_lane_scan.py tests/scanning/test_short_lane_admission.py tests/scanning/test_build_alert_simple_first.py
python scripts/dev/testrun.py file tests/scanning/test_plan_engine_parity.py
python scripts/dev/testrun.py file tests/scanning/test_no_plan_fallback.py
git status --short
```

Expected: `0 failed`, no skip for an unreachable database. `NameError: name 'config' is not defined` or
`NameError: name 'monkeypatch' is not defined` means the script took one line too many in that file: restore the line. `git status`
shows only files under `tests/`, no golden and no parity test.

- [ ] **Step 6: Commit**

```bash
git add tests
git -c user.email=caominhgiahuy@gmail.com commit -m "test(v280): drop the PLAN_ENGINE_V2 pins that nothing reads any more (V280-28b)"
```

### Task V280-29: Remove the `PLAN_ENGINE_V2` setting and the shadow parity report

**Model:** sonnet — a wide deletion with every hit listed; nothing reads the setting any more.

**Files:**
- Modify: `swingbot/config.py` (the `Field`, `_SEARCH_CLASSES["searchable"]`, `_MODE_VALUES`), `.env.example`, `swingbot/scan_params.py`, `swingbot/core/backtesting/arms/reachability.py`, `swingbot/admin/guide/live_switches.py`, `swingbot/core/backtesting/shadow_log.py` (docstrings)
- Delete: `scripts/reports/shadow_parity_report.py`, `tests/scripts/test_shadow_parity_report.py`
- Modify: `tests/infra/test_config_flags.py`, `tests/test_config_fvg_mode.py`, `tests/admin/test_guide_switches.py`, `tests/admin/test_guide_chapter_text.py`, `tests/scanning/test_cutover.py`, `tests/backtesting/test_wf_engine.py` (comment)
- Modify: `docs/guide/07-trade-plan.md`, `docs/deploy/DOCKER.md`, `docs/deploy/DEPLOY_HETZNER.md`, `docs/claude/architecture.md`, `docs/claude/known-traps.md`, `docs/features/features-plan-engine.md`, `CLAUDE.md`, `AGENTS.md`, `.claude/settings.json`

**Interfaces:**
- Consumes (V280-28, V280-28b): no reader under `swingbot/` but `scan_params.py`, no pin under `tests/`. Consumes
  (V280-2): the table under `### Settings removed by v280`.
- Produces: `config.PLAN_ENGINE_V2` and `ScanParams.plan_engine_v2` are gone. The `Field`, the class entry and the
  dataclass field go together: `tests/infra/test_scan_params_coverage.py` compares them.

**`shadow_log.py` stays** (index Handoff, call 5): the scan writes the compression research lines through it, and
`scripts/reports/shadow_component_report.py` belongs to a feature this plan does not touch. Only its docstrings change.

A stored gate rejection may still carry `plan_engine_v2` in its `scan_params`. `gate_counterfactual._scan_params_of`
keeps known names only, so it still rebuilds; no migration.

- [ ] **Step 1: Nothing reads or pins it**

```bash
git grep -n "PLAN_ENGINE_V2\|plan_engine_v2" -- swingbot scripts bot.py admin_ui.py
git grep -nE "PLAN_ENGINE_V2" -- tests
git grep -n "shadow_parity" -- . ':!docs/superpowers'
```

Expected: under `swingbot/` only `config.py` (3), `scan_params.py` (2), `reachability.py`, `live_switches.py`; under
`tests/` only the files of this task, `tests/parity.py` and the two `GUARDS`; `shadow_parity` in `.claude/settings.json`,
`AGENTS.md`, `CLAUDE.md`, `DOCKER.md`, `features-plan-engine.md`, `shadow_log.py`, `test_wf_engine.py` and the report's
own test. Another reader: stop, `BLOCKED`.

- [ ] **Step 2: Change the tests**

`tests/infra/test_config_flags.py`:

- `test_flags_default_to_fully_live`: rename it to `test_the_plan_engine_has_no_rollout_switch` and replace
  `assert config.PLAN_ENGINE_V2 == "on"` with the lines below. The lines V280-19 left in it stay:

```python
    import dataclasses

    from swingbot.scan_params import ScanParams

    assert "PLAN_ENGINE_V2" not in {f.key for f in config.FIELDS}
    assert not hasattr(config, "PLAN_ENGINE_V2")           # v280
    assert "plan_engine_v2" not in {f.name for f in dataclasses.fields(ScanParams)}
```

- delete `test_plan_engine_v2_choices`;
- `test_invalid_mode_falls_back_to_off` proves the general rule on another mode that has no entry in `_MODE_FALLBACK` and
  outlives this plan: `f.attr == "PLAN_ENGINE_V2"` becomes `f.attr == "BEAR_REGIME_MODE"`. Its two assertions stay.

`tests/test_config_fvg_mode.py::test_other_mode_fields_still_fall_back_to_off`: `_field("PLAN_ENGINE_V2")` becomes
`_field("BEAR_REGIME_MODE")`.

`tests/admin/test_guide_switches.py`: drop `"PLAN_ENGINE_V2"` from `SWITCH_NAMES`, `"PLAN_ENGINE_V2": "on"` from
`DEFAULTS`, and the three rows `("PLAN_ENGINE_V2", "on", …)`, `"shadow"`, `"off"`. `BEAR_REGIME_MODE`'s rows keep the
backticked rendering covered.

`tests/admin/test_guide_chapter_text.py::test_chapter_7_exit_numbers_are_placeholders`: delete the row
`("Backtest and live use the same plan", {"PLAN_ENGINE_V2"}),`. The test keeps two rows, so its entry in
`tests/.audit-keep.toml` stays.

`tests/scanning/test_cutover.py`: delete `test_only_scan_params_still_reads_the_engine_switch` (V280-28's pin).

`git rm tests/scripts/test_shadow_parity_report.py`. Its suite is a glob in `tests/suites.toml`: no edit there. No test
deleted here has a row in `tests/.audit-keep.toml` or in the protected inventory:

```bash
grep -nE "test_plan_engine_v2_choices|test_flags_default_to_fully_live|test_shadow_parity_report|test_only_scan_params" tests/.audit-keep.toml docs/superpowers/results/2026-12-07-v268-protected-inventory.json
```

Expected: no output. A hit: delete the entry and the row by hand and add both files to Step 6's `git add`.

Run: `python scripts/dev/testrun.py file tests/infra/test_config_flags.py`
Expected: FAIL in `test_the_plan_engine_has_no_rollout_switch`.

- [ ] **Step 3: Remove the setting and the report**

- `swingbot/config.py`: delete the whole `Field("PLAN_ENGINE_V2", …)` call (from its first line to
  `"compare against legacy numbers for a few sessions before trusting it live."),`); in `_SEARCH_CLASSES["searchable"]`
  `"MTF_ADJACENT_GATE", "PLAN_ENGINE_V2",` becomes `"MTF_ADJACENT_GATE",`; delete
  `"PLAN_ENGINE_V2": ("off", "shadow", "on"),` from `_MODE_VALUES`. The comment above the section becomes
  `# --- Plan Engine v2 (spec 2026-07-11-v2-unified-plan-engine-design) ---`.
- `.env.example`: the section header, its comment and the key (text as V280-5 and V280-19 leave it, from
  `# --- Plan Engine v2 rollout (see README "Plan Engine v2" section) ---` to `PLAN_ENGINE_V2=on`) become the one line
  `# --- Plan Engine v2 ---`. The keys below it stay.

- `swingbot/scan_params.py`: delete `plan_engine_v2: bool` and `plan_engine_v2=config.PLAN_ENGINE_V2,`.
- `swingbot/core/backtesting/arms/reachability.py`: delete the `"PLAN_ENGINE_V2": _outside(…)` row.
- `swingbot/admin/guide/live_switches.py`: delete `"PLAN_ENGINE_V2": _cfg("PLAN_ENGINE_V2", _backticked),`.
  `_backticked` stays (`BEAR_REGIME_MODE`).
- `git rm scripts/reports/shadow_parity_report.py`; in `.claude/settings.json` delete the line
  `"Bash(python scripts/reports/shadow_parity_report.py:*)",`.
- `swingbot/core/backtesting/shadow_log.py`: the module docstring becomes

```python
"""JSONL logs of research plans that are never posted: `shadow_plans.jsonl` (read by
scripts/reports/shadow_component_report.py) and `compression_shadow.jsonl`. The v2
cutover comparison these lines were first written for ended with v280."""
```

  and `append`'s docstring ends `They are only written when supplied; an untagged line stays byte-for-byte what it was.`
- `tests/backtesting/test_wf_engine.py`: the comment `An untagged line must stay exactly as before --
  shadow_parity_report.py already reads this file and must not see new keys it doesn't expect.` becomes
  `# An untagged line must stay exactly as before: no new keys.` The assertion stays.

- [ ] **Step 4: Documentation**

`docs/guide/07-trade-plan.md`: delete the source line `  - swingbot/config.py:PLAN_ENGINE_V2` and the paragraph
`Everything in this chapter describes the plan engine setting `on`; it is now {{PLAN_ENGINE_V2}}.` with one blank line; set
`reviewed_for:` to the `bot` value in `VERSION.json`. The glossary's "Shadow mode" is about strategy alerts and stays.

`docs/deploy/DOCKER.md`: delete the section `### Plan Engine v2 rollout flag` (V280-19's heading) up to, not including,
`## Admin UI`.

`docs/claude/architecture.md` § Scan pipeline: the text from `` `plan_numbers_for_display()` in embeds.py is THE cutover
switch `` to `` `backtesting/shadow_log.py`. `` becomes

```markdown
  `plan_numbers_for_display()` in embeds.py decides whether an alert shows the
  v2 plan's numbers or, when the plan could not be built, the scenario's own —
  route any new consumer of plan prices through it. The engine has no switch
  (v280); `backtesting/shadow_log.py` only writes research logs.
```

`docs/claude/known-traps.md`, the bullet "A clamped stop sits at no structural level.":

- `It reaches an alert only with` / `` `PLAN_ENGINE_V2=on`, and then the clamped stop shows everywhere in the `` / `alert:`
  becomes `It shows everywhere in the` / `alert:`;
- `` In `shadow`, the scenario's unclamped stop is what posts. `` becomes `An alert whose v2 plan could not be built posts
  the scenario's unclamped stop.`

`docs/features/features-plan-engine.md` (as V280-5 and V280-19 leave it):

- the sentence `Rollout is gated by one flag (in …, hot-reloadable):` and the flag table become

```markdown
The engine has no switch: every alert is priced from a v2 plan. When a plan
cannot be built, a confirmed live price drops the alert; without a confirmed
price it posts the scenario's own numbers.
```

- V280-19's "The plan manager has no switch: …" and V280-5's "Scaling out has no switch: …" paragraphs stay;
- the paragraph that starts `` **The default ships fully live** (`PLAN_ENGINE_V2=on`) `` goes, up to and including the
  sentence about staging the rollout.

`docs/deploy/DEPLOY_HETZNER.md` § Settings removed by v280, one row:

```markdown
| `PLAN_ENGINE_V2` | `on` | V280-29 |
```

`CLAUDE.md` § Commands: delete the line `python scripts/reports/shadow_parity_report.py …`. `AGENTS.md` § Commands: delete
the same command's line. Both files only shrink, which `AGENTS.md`'s 32,768-byte cap needs. They ship in this commit.

- [ ] **Step 5: Run the tests and the leftover check**

```bash
python scripts/dev/testrun.py file tests/infra/test_config_flags.py
python scripts/dev/testrun.py file tests/infra/test_scan_params.py
python scripts/dev/testrun.py file tests/infra/test_scan_params_coverage.py
python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py
python scripts/dev/testrun.py file tests/test_config_fvg_mode.py
python scripts/dev/testrun.py file tests/backtesting/arms/test_reachability.py
python scripts/dev/testrun.py file tests/backtesting/test_knob_observability.py
python scripts/dev/testrun.py file tests/backtesting/test_gate_counterfactual.py
python scripts/dev/testrun.py file tests/backtesting/test_shadow_log.py
python scripts/dev/testrun.py file tests/backtesting/test_wf_engine.py
python scripts/dev/testrun.py file tests/admin/test_guide_switches.py
python scripts/dev/testrun.py file tests/admin/test_guide_chapter_text.py
python scripts/dev/testrun.py file tests/admin/test_guide_content.py
python scripts/dev/testrun.py file tests/admin/test_api_v1_system_settings.py
python scripts/dev/testrun.py file tests/scanning/test_cutover.py
python scripts/dev/testrun.py file tests/scanning/test_plan_engine_parity.py
python scripts/dev/testrun.py file tests/scanning/test_no_plan_fallback.py
python scripts/dev/testrun.py file tests/scanning/test_posting_parity.py
python scripts/dev/testrun.py file tests/dev/test_parity_helper.py
python scripts/dev/testrun.py file tests/dev/test_agents_md_size.py
python scripts/dev/testrun.py file tests/dev/test_audit_protect.py
python scripts/dev/testrun.py file tests/dev/test_audit_inventory.py
python scripts/dev/testrun.py file tests/dev/test_readme_paths.py
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
python -m json.tool .claude/settings.json > /dev/null && echo json ok
python scripts/dev/complexity_gate.py
wc -c AGENTS.md
git status --short
git grep -nE "PLAN_ENGINE_V2|plan_engine_v2|shadow_parity" -- . ':!docs/superpowers'
```

Expected: `0 failed` everywhere; `json ok`; the gate passes; `AGENTS.md` is smaller than before this task. `git status` lists no golden and no parity test. The
grep hits the `DEPLOY_HETZNER.md` row, `tests/infra/test_config_flags.py`, `tests/parity.py`, the `GUARDS` of
`tests/scanning/parity_scan.py` and `tests/scanning/test_posting_parity.py`, and the test name
`test_closed_trade_embed_trade_id_field_shows_plan_engine_v2_suffix_when_v2` in `test_embeds_v3.py`, which is about the
"Plan Engine v2" footer and stays.

- [ ] **Step 6: Commit**

```bash
git add swingbot/config.py .env.example swingbot/scan_params.py swingbot/core/backtesting/arms/reachability.py swingbot/core/backtesting/shadow_log.py swingbot/admin/guide/live_switches.py scripts/reports tests/scripts tests/infra/test_config_flags.py tests/test_config_fvg_mode.py tests/admin/test_guide_switches.py tests/admin/test_guide_chapter_text.py tests/scanning/test_cutover.py tests/backtesting/test_wf_engine.py docs/guide/07-trade-plan.md docs/deploy/DOCKER.md docs/deploy/DEPLOY_HETZNER.md docs/claude/architecture.md docs/claude/known-traps.md docs/features/features-plan-engine.md CLAUDE.md AGENTS.md .claude/settings.json
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): PLAN_ENGINE_V2 and the shadow parity report removed (V280-29)"
```

# Phase 16 — Release A

### Task V280-30: Release A: ship Group 1

**Model:** sonnet — a fixed checklist; the two decisions in it (go-ahead, rollback) belong to the partner.

**Files:**
- Modify: `VERSION.json`, `swingbot/admin/version_history.json`, `docs/deploy/DEPLOY_HETZNER.md` (§ Settings removed by v280), `docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md` (`## Handoff`)

**Interfaces:**
- Consumes: every Group 1 task (V280-1..V280-29) merged to `main` or listed under `### Skipped removals`; V280-1's
  read-back table; V280-2's section `### Settings removed by v280`; every parity file of parts 2 and 3.
- Produces: bot version `<A>`, its deploy time and the rollback commit in the index `## Handoff`; V280-41 repeats this
  task for Group 2, and Group 2's gates count their 14 days from deploys that include this one.

The controller runs this task itself: it asks the partner and it touches production. Code only, **no `.env` edit**.
This is not the plan's `/close-out`; Group 2 is still open and the plan stays in `plans/`.

- [ ] **Step 1: Group 1 is complete**

```bash
git log --format="%h %cs %s" --grep="(V280-" main
sed -n '/^### Skipped removals/,/^## /p' docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
```

Expected: every id V280-1..V280-29, with its `b` tasks, has a commit or a skipped line. A skipped removal does not
block the release; a task that is in neither list does. If the work sits in a worktree, merge it first
(`worktree-lifecycle`), but do not push.

- [ ] **Step 2: Leftover sweep over all removed keys**

```bash
for k in DD_THROTTLE_ENABLED EXTENDED_HOURS_EXIT_CHECK SCALE_OUT_ENABLED INTRADAY_MANAGER_V2 INTRADAY_RTH_ONLY ALPACA_ENABLED TAPE_SHARED_ENABLED PLAN_REBUILD_ENABLED ANALYSIS_CACHE ADMIN_STORE_SNAPSHOT ADMIN_PREBUILT_VIEWS ADMIN_REFRESHER PLAN_ENGINE_V2; do
  echo "== $k"; git grep -nw "$k" -- . ':!docs/superpowers'
done
```

Leave out the keys under `### Skipped removals`. Allowed hits: the rows of § Settings removed by v280 and dated history
in `DEPLOY_HETZNER.md`, tests that assert the absence, `tests/parity.py`, the `GUARDS` tuples. Also allowed are the hits
that a removal task's own closing step names. Anything else is a leftover: fix it in a commit of its own with that
task's id, and run the test file it belongs to.

- [ ] **Step 3: Guide, parity net, complexity**

The base is the commit before the first v280 code commit:

```bash
BASE=$(git log --reverse --format=%H --grep="(V280-3)" main | head -1)^
python scripts/dev/guide_sources.py $BASE..HEAD
```

For each chapter it names: read it against the diff. Text that is no longer true is corrected, with `reviewed_for:` at
the `bot` value in `VERSION.json`, in its own commit. Nothing to correct: the index paragraph of Step 8 says `guide: no reader-visible change`.

`/replicate-prod-db` once per session, then one file at a time:

```bash
python scripts/dev/testrun.py file tests/scanning/test_plan_engine_parity.py
python scripts/dev/testrun.py file tests/scanning/test_no_plan_fallback.py
python scripts/dev/testrun.py file tests/scanning/test_posting_parity.py
python scripts/dev/testrun.py file tests/planning/test_parity_manager_session.py
python scripts/dev/testrun.py file tests/commands/test_stream_tape_parity.py
python scripts/dev/testrun.py file tests/marketdata/test_fetch_parity.py
python scripts/dev/testrun.py file tests/admin_perf/test_production_mode_goldens.py
python scripts/dev/testrun.py file tests/dev/test_parity_helper.py
python scripts/dev/testrun.py file tests/test_config_v280_keys.py
python scripts/dev/testrun.py file tests/dev/test_audit_inventory.py
python scripts/dev/complexity_gate.py
```

Expected: `0 failed`, `0 xfailed`, no skip for an unreachable database, and the gate passes. Then prove that no golden
changed since it was recorded:

```bash
for f in tests/scanning/golden/plan_engine_parity.json tests/scanning/golden/posting_parity.json tests/planning/golden/manager_session.json tests/commands/golden/stream_tape_parity.json tests/marketdata/golden/fetch_parity.json tests/admin_perf/golden_prod; do
  echo "== $f"; git log --format="%h %cs %s" -- "$f"
done
```

Expected: only commits of V280-9..V280-14 (with their `b` tasks). A later commit that touched one is a
finding: stop and show it to the partner. No full suite here; CI runs it after the push.

- [ ] **Step 4: Bump the bot patch**

`VERSION.json` is the only source for the number; read it now, never from this plan. Raise `bot` by one patch, set
`bot_updated` to the output of `date -u "+%Y-%m-%d %H-%M-%S"`, leave `ui` alone. Then:

```bash
git diff origin/main --stat -- VERSION.json
git add VERSION.json
git -c user.email=caominhgiahuy@gmail.com commit -m "release(bot): <A> -- finished feature switches removed, defaults match production (V280-30)"
python scripts/dev/build_version_matrix.py
git add swingbot/admin/version_history.json
git -c user.email=caominhgiahuy@gmail.com commit -m "chore(version): regenerate version_history.json for bot <A> (V280-30)"
```

The script reads git history, so it runs after the first commit. It always writes the file, `--help` included. If other
work on `main` already raised the number since the last deploy, still bump: one version, one content.

- [ ] **Step 5: What would be deployed, and what is the way back**

Read-only on the VM:

```bash
bash scripts/ops/ssh-hetzner.sh "cat /opt/swing-bot/backups/deploy_hold.json 2>/dev/null || echo 'no deploy hold'"
bash scripts/ops/ssh-hetzner.sh "tail -3 /opt/swing-bot/backups/deploys.jsonl"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose ps"
git fetch origin && git log --oneline origin/main..main
```

The last line of `deploys.jsonl` is the way back: note its `git_sha` and `bot_image`. A deploy hold: stop, a rollback is
in force; tell the partner. The last command lists what the push carries. Commits that are not v280's (another
session's work) go into the question of Step 6 by name.

The gate of every removal needed its key live in production; nothing in this release needs a new `.env` value. Check
that the keys of § Settings removed by v280 are still in the VM's `.env`, names only:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep -oE '^(INTRADAY_MANAGER_V2|INTRADAY_RTH_ONLY|ALPACA_ENABLED|TAPE_SHARED_ENABLED|PLAN_REBUILD_ENABLED|ANALYSIS_CACHE|ADMIN_STORE_SNAPSHOT|ADMIN_PREBUILT_VIEWS|ADMIN_REFRESHER|PLAN_ENGINE_V2)=' .env"
```

A key of the table that is missing here only matters for a rollback to the image before v280. Name it in the question;
do not add it.

- [ ] **Step 6: Ask the partner, then push**

A push to `main` deploys by itself, so the question comes **before** the push. Use `AskUserQuestion`, one question:

- Question: "Release A of v280 (bot `<A>`) is ready: `<n>` switches removed, `<m>` skipped, eight defaults now equal
  production. Parity tests are green. Deploy it now? The way back is a rollback to `<git_sha>`, not a switch."
- Options: "Deploy after the US close (Recommended)", "Deploy now", "Do not deploy yet".
- In the descriptions: a deploy restarts all three containers; the first full session after it is read back in Step 8;
  the commits from Step 5 that are not v280's.

No answer or "not yet": stop here. The commits stay local, and `## Handoff` gets one line that says so. "After the
US close" means after 21:00 UTC in winter. On the go-ahead:

```bash
git push origin main
gh run list --branch main --limit 1 --json databaseId,status,conclusion
gh run watch <id> --exit-status
```

Run the watch in the background. A red **test** job: `gh run view <id> --log-failed`, fix the named test or code alone,
commit, push again, watch again; nothing was deployed. A red **deploy** or health job: stop, change nothing on the VM,
tell the partner what the job printed.

- [ ] **Step 7: Verify on the VM**

```bash
bash scripts/ops/ssh-hetzner.sh "tail -1 /opt/swing-bot/backups/deploys.jsonl"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose ps && cat VERSION.json"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python scripts/dev/smoke_spa.py --from-config"
bash scripts/ops/ssh-hetzner.sh "grep -i 'slash' /opt/swing-bot/logs/*.log | tail -5"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose logs --since 15m bot admin refresher 2>&1 | grep -E 'ERROR|Traceback|AttributeError' | tail -20"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python -" <<'PY'
import swingbot.config as c
GONE = """DD_THROTTLE_ENABLED EXTENDED_HOURS_EXIT_CHECK SCALE_OUT_ENABLED INTRADAY_MANAGER_V2 INTRADAY_RTH_ONLY
ALPACA_ENABLED TAPE_SHARED_ENABLED PLAN_REBUILD_ENABLED ANALYSIS_CACHE ADMIN_STORE_SNAPSHOT
ADMIN_PREBUILT_VIEWS ADMIN_REFRESHER PLAN_ENGINE_V2""".split()
print("still there:", [k for k in GONE if hasattr(c, k)])
for k in "DAILY_DELTA_FETCH MARKETDATA_LAYER MARKETDATA_ASYNC STREAM_MONITOR ALERT_EARLY_POST".split():
    print(k, getattr(c, k, "(removed)"))
PY
```

Expected: the new deploy line carries the pushed commit; bot, admin and refresher are up and healthy; `VERSION.json`
shows `<A>`; the smoke test passes; no failed slash-command sync (remedy: `DEPLOY_HETZNER.md` § After every deploy or
rollback); no new error; "still there" lists exactly the skipped removals; the five Group 2 values equal V280-1's table.
An `AttributeError` that names a removed key is a reader the sweep missed: go to "If something is wrong" below.

- [ ] **Step 8: Record the deploy**

`docs/deploy/DEPLOY_HETZNER.md` § Settings removed by v280, directly under the paragraph that starts "v280 deletes
settings":

```markdown
**First v280 image:** bot `<A>`, commit `<sha>`, deployed `<YYYY-MM-DD HH:MM>` UTC. The last image from before v280 is
`<bot_image of Step 5>` (commit `<git_sha of Step 5>`); a rollback to it or to anything older needs the keys below.
```

The index's `## Handoff`, a new paragraph:

```markdown
**Release A (V280-30):** bot `<A>`, commit `<sha>`, deployed `<YYYY-MM-DD HH:MM>` UTC, partner go-ahead `<date>`. Way
back: `/rollback` to `<git_sha of Step 5>`. Removed: `<keys>`. Skipped: `<keys or none>`. <guide: no reader-visible
change | chapters <n> updated>. First full session read-back: pending, session <YYYY-MM-DD>.
```

```bash
git add docs/deploy/DEPLOY_HETZNER.md docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
git -c user.email=caominhgiahuy@gmail.com commit -m "docs(v280): release A deployed -- version, time and way back (V280-30)"
```

A push of this commit deploys the same code once more. Keep it for the push that carries Step 9's result.

- [ ] **Step 9: Read back the first full session**

After the US close of the first full NYSE session that ran on `<A>`; `<D>` is that session's date, `<P>` the session
before the deploy. Read-only, through `prod-inspector` or directly:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/ops/events_report.py --date <D>"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/ops/events_report.py --date <P>"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -c \"SELECT (created_at AT TIME ZONE 'America/New_York')::date AS day, count(*) AS plans FROM plans WHERE created_at > now() - interval '10 days' GROUP BY 1 ORDER BY 1\""
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -c \"SELECT (opened_at AT TIME ZONE 'America/New_York')::date AS day, count(*) AS trades, count(*) FILTER (WHERE doc->>'plan_id' IS NULL) AS without_plan FROM trades WHERE opened_at > now() - interval '10 days' GROUP BY 1 ORDER BY 1\""
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -c \"SELECT key, updated_at, doc FROM bot_heartbeat\""
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose logs --since 24h bot 2>&1 | grep -cE 'plan manager tick failed'"
```

| Check | Good |
|---|---|
| Scans | about as many as on `<P>`; `duration_p50_s` within a quarter of it |
| Plans and trades | both present, or none on a day whose funnel shows only gate rejections; `without_plan` not above the earlier days |
| Manager | the heartbeat's monitor entry is current; `0` failed ticks |
| Latency | `touch_to_detect` has samples if a level was touched |
| Top errors | no type or logger that `<P>` did not have |
| Providers | the same providers as on `<P>`, Alpaca among them |

The counts of one day vary with the market; they show that a path still works, not that it is equal. Equality is what
the parity tests prove.

Replace `First full session read-back: pending, …` in the index by one sentence with the numbers of both days, then:

```bash
git add docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
git -c user.email=caominhgiahuy@gmail.com commit -m "docs(v280): release A first full session read back (V280-30)"
```

**If something is wrong** in Step 7 or 9: no removed switch can be turned back on. Tell the partner what broke and
propose, with `AskUserQuestion`, either the rollback (`/rollback`, `scripts/ops/rollback_code.sh`, to the commit of Step
5; `.env` still holds every key it needs) or a fix on `main` with a new patch version. Run neither without the answer.
A hand edit on the VM is mirrored back with `mirror-prod`.

