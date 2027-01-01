# v280 — Feature-switch cleanup (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** bot patch (one per release: V280-30 and V280-41)
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-12-21-v280-feature-switch-cleanup-design.md](../specs/2026-12-21-v280-feature-switch-cleanup-design.md)
**Brief:** `.superpowers/briefs/2026-12-21-v280-feature-switch-cleanup.md` (gathered at `04502d399`; line numbers move when v281 lands)

## Goal

A production audit on 2026-12-21 compared the 93 non-sensitive settings the live bot had loaded with the code
that reads them. Some do nothing: `DD_THROTTLE_ENABLED`, `EXTENDED_HOURS_EXIT_CHECK` and `SCALE_OUT_ENABLED`
gate no code, and three research settings sit on the live Settings page although only replay reads them. Others
are rollback switches for migrations that finished weeks or months ago. Each of those keeps an old code path
alive beside the live one, so every later change has to reason about both. Several also default to the old path,
so a lost `.env` line or a fresh install silently brings it back.

Once this ships, the Settings page shows only settings that do something. A fresh install starts the way
production runs. Fourteen finished switches and the branches behind them are gone, and the live branch is the
only one. The operator loses a rollback by switch for those features; the rollback becomes the previous image,
and every runbook that named a switch says so.

It works in two steps. First the dead keys go, the research keys are hidden from the page, and eight defaults
become the value production already runs. Then, before any branch is deleted, the plan records what production's
settings produce today: a fake scan with LONG and SHORT alerts, a scripted manager session, a posting pass,
recorded fetches and the admin pages. Each removal deletes one switch and must reproduce those recordings
unchanged. A switch goes only when its feature is closed out and its code has been unchanged on production for
14 days. Switches still waiting for a date or for v262 sit in a second group with its own release.

The plan leaves the drawdown ladder, the sizing maths and every off-by-default feature alone. Five emergency
switches stay (`SESSION_MODEL`, `RTH_BAR_SOURCE`, `EXT_ENTRIES`, `STALE_FRAME_GUARD`, `FRESHNESS_BY_DATE`), as do
`TRAINING_DATA_SOURCE`, `AVWAP_LEVELS_ENABLED`, `ALERT_SIMPLE_FIRST` and the `MARKETDATA_ASYNC` switch itself.
Nothing production scans, alerts, sizes or posts may change.

It worked if every recording still matches after the last removal, no removed key is left in the code, the
guide or `.env.example`, and the first full session after each release shows the usual scan, plan and alert
logs with no new error.

## Architecture

- **Settings:** `config.Field` gains one attribute, `hidden: bool = False`. Only
  `admin/api_v1/system.py::_settings_document` reads it. Every other consumer of `FIELDS` (knobs, `.env` writer,
  import, export, validation, reachability) keeps seeing the field.
- **Parity:** `tests/parity.py` pins the schema defaults plus production's switch values, and skips a switch that
  has left `FIELDS`. So a parity test needs no edit when a switch is removed, and its golden stays frozen. There
  is one harness per family: plan engine, manager, posting and stream, fetch, admin.
- **Seams:** where the suite relied on a switch's old value, an earlier task replaces that reliance with a
  patch on code that survives the removal. The removal is then a pure deletion.
- **Removal:** read sites collapse to the live branch, then the `Field`, `.env.example` line, key tests, guide,
  reachability row and runbook go in the same commit. `PLAN_ENGINE_V2` and `MARKETDATA_LAYER` are large, so
  their read sites collapse first, in commits of their own, while the `Field` still exists.
- **Two groups:** Group 1 (V280-1..30) is a mergeable unit with its own release. Group 2 (V280-31..41) holds
  `STREAM_MONITOR`, `ALERT_EARLY_POST`, `DAILY_DELTA_FETCH` and `MARKETDATA_LAYER`.

## Global Constraints

- **Start gate:** v281's code tasks (V281-1..V281-16) are on `main` before V280-1 starts; v281 edits
  `plan_store.py`, `plan_manager.py`, `scan_run.py`, `fetch.py`, `daily_delta.py` and `config.py` first. Check:
  `git grep -n "def _spot_batch_worker" -- swingbot/core/scanning/fetch.py` and
  `git grep -n "HEAP_TRIM" -- swingbot/config.py` both hit (or V281-19 removed `HEAP_TRIM` again: read v281's
  `## Handoff`). Re-find every anchor by symbol, never by the brief's line numbers.
- **Production is byte-identical.** One changed byte of a plan, size, alert or admin body is a failed task. A
  parity golden is never edited to make a removal pass.
- **One switch per commit.** A commit never touches two switches. `PLAN_ENGINE_V2` and `MARKETDATA_LAYER` may take
  several commits; every one of them leaves production's value working.
- **G3, exactly these eight:** `DAILY_DELTA_FETCH`, `PLAN_REBUILD_ENABLED`, `TAPE_SHARED_ENABLED` become `"true"`;
  `MARKETDATA_LAYER`, `STREAM_MONITOR`, `ALERT_EARLY_POST`, `ANALYSIS_CACHE`, `MARKETDATA_ASYNC` become `"on"`. A key
  whose production value is not that one is left alone and goes to the partner.
- **Never touched:** `SESSION_MODEL`, `RTH_BAR_SOURCE`, `EXT_ENTRIES`, `STALE_FRAME_GUARD`, `FRESHNESS_BY_DATE`,
  `TRAINING_DATA_SOURCE`, `AVWAP_LEVELS_ENABLED`, `ALERT_SIMPLE_FIRST` (value and default), the throttle ladder, the
  streak multiplier, any group 3 feature.
- **Production `.env` keeps every removed key** until no pre-v280 image is a rollback target. No task edits it.
- **Production access is read-only** through `scripts/ops/ssh-hetzner.sh` or `prod-inspector`. Every production
  change is listed in `## Production changes` and waits for the partner's go-ahead.
- Never print a `.env` value. Values quoted in the docs are the non-sensitive switch values only.
- Every function ends under complexity 15 and none rises (`python scripts/dev/complexity_gate.py` exits 0;
  `--update` when a baseline entry shrinks).
- Retired-branch tests are deleted, never skipped. A test that covered both branches keeps the live half.
- `docs/claude/` or `CLAUDE.md` edits ship the matching `AGENTS.md` lines in the same commit
  (`python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py`).
- Per-task verification is the narrow run (`python scripts/dev/testrun.py file <test>`). No task runs the full
  suite. CI skips the database tests, so each task's DB-backed files are run locally, after one
  `/replicate-prod-db` per session.
- Implementation commits are scoped per task, author and committer `caominhgiahuy@gmail.com`.

### Eligibility gate (every removal task, first step)

A removal starts only when all three hold. The rule is the spec's; the check is this:

1. **Closed out:** the feature's plan is in `docs/superpowers/plans/implemented/`.
2. **Live value without a break:** the switch's row in V280-1's table (`## Handoff` § Production read-back) shows
   the live value and no rollback in the last 14 days. A read-back older than 3 days is repeated first.
3. **Guarded code unchanged for 14 days on production.** For each function in the table below:
   `git log -s --since="21 days ago" --format="%h %cs %s" -L ":def <function>(:<file>"`. Then find the release that
   carried the newest commit in the read-back's deploy list; its deploy must be at least 14 days old. v280's
   own commits do not count: they are behaviour-preserving and parity-checked.

**If the gate is closed:** do not start the task. Add one line to `## Handoff` § Skipped removals (switch, failed
check, earliest date) and go to the next task. The switch keeps its corrected default. A skipped switch is taken
up again before V280-41; its task text stays valid.

| Switch | Task | Guarded functions | Newest change known on 2026-12-23 | Expected open |
|---|---|---|---|---|
| `INTRADAY_MANAGER_V2` | V280-19 | `plan_manager.py`: `run_manager_tick`, `last_poll_demand`, `last_poll_check_errors`, `run_notice_sweep` | `39a0bbdca`, 12-11 (v263) | 12-26 |
| `INTRADAY_RTH_ONLY` | V280-20 | `plan_manager.py`: `PlanManager.poll` (use `-L '/def poll(/,/^    def /:<file>'`), `_poll_window` | `8294ea61b`, 12-13 (v267, on `main` 12-15) | 12-29 |
| `ALPACA_ENABLED` | V280-21 | `router.py`: `_active_provider`, `stats`; `daily_delta.py`: `basis_for`; `data_store.py`: `_intraday_provider` | `ed9e2afcf`, 12-12 (v266) | 12-27 |
| `TAPE_SHARED_ENABLED` | V280-22 | `loops.py`: `tape_feed`; `admin/api_v1/market.py`: `_tape_shared` | `2f21bac15`, 12-13 (v267, on `main` 12-15) | 12-29 |
| `PLAN_REBUILD_ENABLED` | V280-23 | `requote.py`: `iter_fresh`, `__init__`; `rebuild.py`: `rebuild_before_post` | `64b7e6bb6`, 12-11 (v263) | 12-26 |
| `ANALYSIS_CACHE` | V280-24 | `structure.py`: `analysis_cache_mode`, `cache_for_mode`; `scan_run.py`: `_analysis_cache` | `9939d8fcf`, 12-08 (v245) | open since 12-22 |
| `ADMIN_STORE_SNAPSHOT` | V280-25 | `conditional.py`: `_eligible`; `snapshot_listener.py`: `_start_on_first_request`; `store_snapshot.py`: `enabled` | none since November | open |
| `ADMIN_PREBUILT_VIEWS` | V280-26 | `fingerprints.py`: `prebuilt_on` | `0a9af35c1`, 11-30 (v250) | open |
| `ADMIN_REFRESHER` | V280-27 | `admin_refresh.py`: `refresher_on` | none since November | open |
| `PLAN_ENGINE_V2` | V280-28 | `analyze.py`: `attach_plan_v2`; `scan_run.py`: `_issue_blocked`, `_attach_merged_plan`, `_live_plan`; `short_run.py`: `_alert_for`, `_log_trade`; `rebuild.py`: `_rejection`; `plan_table.py`: `plan_numbers_for_display` | `774552893`, 12-13 (v267, on `main` 12-15) | 12-29 |
| `STREAM_MONITOR` | V280-31 | `stream_monitor.py`: `_active`; `stream_watch.py`: `_enabled_from_config` | v263 closed 12-17 | 12-31 |
| `ALERT_EARLY_POST` | V280-32 | `scan_run.py`: `_early_reserve_cap` | v263 closed 12-17 | 12-31 |
| `DAILY_DELTA_FETCH` | V280-33 | `fetch.py`: `_crawl_latest_data`, `_crawl_delta`; `plan_manager.py`: `_manager_daily` | V262-26b will change it | V262-26b's deploy + 14 days |
| `MARKETDATA_LAYER` | V280-36 | `layer.py`: `get`, `lease`; `data.py`: `get_current_price_batch`; `plan_manager.py`: `monitor_quotes` | V262-26b will change its callers | V262-26b's deploy + 14 days |

The dates assume each change was deployed the day it reached `main`; V280-1's deploy list decides.

### Removal checklist (every removal task ends with it)

1. Read sites hold the live branch only; dead helpers, imports and docstring mentions are gone.
2. `swingbot/config.py`: the `Field`, and its entries in `_MODE_VALUES`, `_MODE_FALLBACK` and `_SEARCH_CLASSES`.
3. `.env.example`: the key and the comment that explains it.
4. `tests/conftest.py`: the key's pin. Key tests (`tests/test_config_v*_keys.py`, `tests/infra/test_config_flags.py`):
   the key's row and its neighbour assertions.
5. Runbook text that named the switch as a rollback now names the image rollback
   (`docs/deploy/DEPLOY_HETZNER.md` § Rolling back, `scripts/ops/rollback_code.sh`).
6. One row in `DEPLOY_HETZNER.md` § Settings removed by v280 (V280-2 creates the table).
7. Guide chapter, guide placeholder, reachability row, `known-traps.md`, `architecture.md`, `AGENTS.md` where the
   brief §2.3 names them.
8. `git grep -n "<KEY>" -- . ':!docs/superpowers'` hits only the V280-2 table and dated history lines.
9. The family's parity test passes with its golden file unchanged (`git status --short` shows no golden).

## Production changes (each waits for the partner's go-ahead)

No task runs one of these unattended. The task prepares it, then the controller asks with `AskUserQuestion`.

| When | Change | Task |
|---|---|---|
| Group 1 done | push and deploy release A (code only, no `.env` edit) | V280-30 |
| Group 2 done | push and deploy release B (code only, no `.env` edit) | V280-41 |
| Later, once no pre-v280 image is a rollback target | delete the removed keys from the VM `.env` through `mirror-prod`, never `sed -i`; `scripts/ops/env_set.py` cannot delete a key today, so this first needs a tested `--unset` option | not a task: written down by V280-2, listed for the partner by V280-41 |

## Parallelisation

Most tasks edit `swingbot/config.py`, `.env.example`, `tests/conftest.py` and `DEPLOY_HETZNER.md`, so the removals
run one after another. Parallel work exists where files are disjoint:

| Wave | Tasks | Why this order |
|---|---|---|
| A1 | V280-1, V280-2 | disjoint: V280-1 writes only this index, V280-2 only `DEPLOY_HETZNER.md` |
| A2 | V280-3 → V280-4 → V280-5 → V280-6 → V280-7 → V280-8 | all edit `config.py` / `.env.example`; V280-7's pins must exist before V280-8 flips the defaults; V280-8 also needs V280-1's values |
| B1 | V280-9, V280-11, V280-13, V280-14 | new test files only, disjoint; all consume `tests/parity.py` (V280-7) and start after V280-8 |
| B2 | V280-9b, V280-10, V280-12; V280-11b | 9b, 10 and 12 consume V280-9's `parity_scan` and are disjoint; 11b follows V280-11 |
| B3 | V280-12b | reuses the fake `Bot` of V280-12's test file |
| C1 | V280-15 | edits `plan_manager.py` and about 23 test files; proves itself with V280-11b |
| C2 | V280-16 | after V280-15: both edit `tests/helpers.py`, `test_feed_close_routes.py` and other shared test files |
| C3 | V280-17 → V280-18 | both edit `tests/conftest.py`; V280-17 also edits scan tests after V280-16 |
| D | V280-19 → … → V280-27, one at a time | each edits `config.py`, `.env.example`, `DEPLOY_HETZNER.md`, `tests/conftest.py`; V280-20 needs V280-15, V280-23 needs V280-17, V280-24 needs V280-18; V280-26 edits `snapshot_job.py` before V280-27 |
| E | V280-28 → V280-28b → V280-29 → V280-30 | `PLAN_ENGINE_V2` last in the group (largest); the release after every Group 1 task is merged or listed as skipped |
| F1 | V280-31 → V280-32 | date gate 12-31; both edit `config.py` and the v263 key tests |
| F2 | V280-33 → V280-33b | V280-33 needs V262-26b merged; V280-33b waits for its 14 days in production, and F3 does not wait for V280-33b |
| F3 | V280-34 → V280-34b → V280-35 → V280-35b | V280-34 adds the seam, V280-34b flips the root pin; V280-35 and V280-35b then move the admin suites, in shared files |
| F4 | V280-36 → V280-37 → V280-37b → V280-38 → V280-38b → V280-39 → V280-39b → V280-40 → V280-41 | callers collapse before the shared layer; the `Field` goes last |

**Tests and the shared database.** `tests/db/conftest.py` names one test database per checkout and xdist worker.
Two pytest runs started side by side from the *same* checkout therefore share one database and truncate each
other's tables. Two runs from different worktrees do not.

- **Never touch Postgres, may run beside anything:** `tests/test_config_*.py`, `tests/infra/test_config_flags.py`,
  `tests/infra/test_env_example_sync.py`, `tests/infra/test_scan_params*.py`, `tests/backtesting/arms/test_reachability.py`,
  `tests/admin/test_guide_*.py`, `tests/dev/`, `tests/hooks/`, `tests/marketdata/test_fetch_parity.py`,
  `tests/analysis_cache/test_structure_cache.py`.
- **Use the store, one run at a time per checkout:** every `tests/planning/test_plan_manager_*` and
  `tests/planning/test_parity_manager_session.py`, `tests/scanning/` files that log trades (the parity scan
  included), `tests/admin*/`, `tests/refresher/`, `tests/commands/`, `tests/tracking/`, `tests/db/`.
- Parallel tasks of wave B1 therefore run their DB-backed files in turn, or each in its own worktree.

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-12-21-v280-feature-switch-cleanup_1-settings-defaults.md` | V280-1..V280-8 | read-back, dead keys, hidden research keys, test pins, eight defaults |
| 2 | `2026-12-21-v280-feature-switch-cleanup_2-plan-manager-parity.md` | V280-9..V280-11 | plan-engine parity scan, the failed-build pins, the manager session golden |
| 3 | `2026-12-21-v280-feature-switch-cleanup_3-posting-fetch-admin-parity.md` | V280-12..V280-14 | posting, stream and tape parity, fetch parity, production-mode admin goldens |
| 4 | `2026-12-21-v280-feature-switch-cleanup_4-test-seams.md` | V280-15..V280-18 | the seams four removals need |
| 5 | `2026-12-21-v280-feature-switch-cleanup_5-removals-manager-data.md` | V280-19..V280-23 | manager, Alpaca flag, tape and rebuild switches |
| 6 | `2026-12-21-v280-feature-switch-cleanup_6-removals-cache-admin.md` | V280-24..V280-27 | analysis cache and the three admin switches |
| 7 | `2026-12-21-v280-feature-switch-cleanup_7-plan-engine-release-a.md` | V280-28..V280-30 | `PLAN_ENGINE_V2` and release A |
| 8 | `2026-12-21-v280-feature-switch-cleanup_8-stream-early-delta.md` | V280-31..V280-33 | Group 2: stream, early post, daily delta |
| 9 | `2026-12-21-v280-feature-switch-cleanup_9-layer-seams.md` | V280-34..V280-35b | Group 2: tests off the layer's `off` mode |
| 10 | `2026-12-21-v280-feature-switch-cleanup_10-layer-removal-release-b.md` | V280-36..V280-39 | Group 2: the bot, the layer and the admin without the `off` mode |
| 11 | `2026-12-21-v280-feature-switch-cleanup_11-setting-release-b.md` | V280-39b..V280-41 | Group 2: the refresher, the `MARKETDATA_LAYER` setting and release B |

## Handoff

**Decisions (partner, 2026-12-23), fixed:**

- Delete only the dead `DD_THROTTLE_ENABLED` key. Live sizes do not change.
- `AVWAP_LEVELS_ENABLED` is out of scope: default on, production off, a recorded exception.
- `SESSION_MODEL`, `RTH_BAR_SOURCE`, `EXT_ENTRIES`, `STALE_FRAME_GUARD` and `FRESHNESS_BY_DATE` stay, with every value
  they have today.

**Controller's resolutions, fixed:**

- `ALERT_SIMPLE_FIRST` left G3 because production turned it off (`5d9e1c6e4`). `TRAINING_DATA_SOURCE` stays.
- A failed v2 build is dropped on a confirmed-price rebuild (`rebuild._rejection` answers `no_plan`). It posts
  the scenario's own numbers, without the issue-time heat gate, only when the price is unconfirmed or the item
  is not rebuilt. Both halves are kept and pinned (V280-10). Dropping such an alert is a follow-up, not this plan.
- The test pins for the G3 keys land before the default flip (V280-7 before V280-8), so the suite never changes mode
  silently.
- G2 needs a hidden-field mechanism (`Field.hidden`); `tests/admin/test_api_v1_system_settings.py::
  test_every_configured_field_is_present` changes with it (V280-6).

**Index author's calls (2026-12-23), for the controller to check:**

1. **"Guarded code" is function-level:** the functions that read the switch or that only it selects (table in
   § Eligibility gate). On that reading, v267 and v263 restarted the clock for several switches the spec's table
   calls eligible on 12-21. The spec's rule wins over its table; most open by 12-29.
2. **A typo still means `off`.** `_MODE_FALLBACK` is not touched by V280-8: the spec changes defaults only. So
   `ANALYSIS_CACHE=onn` runs as `off` with the existing warning until the switch is removed.
3. **`ADMIN_REFRESHER` goes in two steps.** V280-27 removes the switch; `refresher_on()` then means "layer on". Its
   roughly 20 request-time `else` branches stay reachable while `MARKETDATA_LAYER=off` is a rollback, so they go
   with the layer (V280-38, V280-39).
4. **`DataSourcesHealth.enabled`** (the Risk page's `data_sources.enabled`) stays in the payload and means "an
   Alpaca key is configured" after V280-21. Production answers `true` before and after.
5. **Shadow tools:** V280-29 deletes `scripts/reports/shadow_parity_report.py` and its test. `shadow_log.py` stays:
   compression research writes through it (`scan_run`), and `shadow_component_report.py` belongs to group 3.
6. **v272 and v279 anchor on `ADMIN_PREBUILT_VIEWS`.** v272's branch already carries its fields. V280-26 re-anchors
   what is on `main` and writes a line into the `## Handoff` of whichever plan is unmerged. The neighbour becomes
   `ADMIN_SLOW_REQUEST_MS`. It never edits another session's worktree.
7. **Goldens and other plans:** when another plan's merge legitimately changes a parity golden before its
   removals ran, that golden is re-recorded in a commit of its own that touches no v280 code, and the line is
   noted here.

8. **Frozen admin goldens** (`tests/admin_perf/golden/`, `tests/admin_snapshots/golden/`) are never regenerated.
   V280-35 serves them from the stored values: money and price fields must still match; only fields that name the
   source or age of a value may join the existing mask, each with a one-line reason in the test.

**Controller, 2026-12-23:** calls 1-8 accepted.

**Part 2 writer (controller accepted 2026-12-29):** Phases 4-5. V280-9 and V280-11 split: the `b` tasks freeze and record the goldens. The session golden leaves out the per-trade running balance and sorts events by plan, so it does not pin exits-before-entries order. Goldens are recorded with v281 on `main`. `pin_production` skips the "Discord Alerts" settings: a golden with embeds passes `ADMIN_PUBLIC_URL`, `ALERT_EMBED_LAYOUT` and the cooldown in `over`. **Every harness isolates `DATA_DIR` before importing scan modules**, which bind it at import; a prototype that did not wrote into this checkout's `data/`.

**Part 3 writer (controller accepted 2026-12-29):** Phases 6-8; **part 4 numbers its phases from 9.** V280-12 split: 12b is stream and tape. V280-17 puts `real_requote` on `test_posting_parity.py`; V280-34 puts `real_marketdata_layer` on all four part-3 test files. The fetch golden records each provider ask once per symbol, sorted, and leaves out spot metals (v281 rewrites that worker). Not checked: what `scripts/dev/select_tests.py` does with a golden it has no route for.

**Part 4 and 5 writers (controller accepted 2026-12-29):** Part 4 is Phases 9-10, part 5 Phases 11-12; **part 6 numbers its phases from 13.** No splits. V280-16 has a table "Left for V280-28", which V280-28 deletes; two of its rows are only the `"shadow"` case of a parametrized test, which a grep for the pin's value misses. **A removal that deletes a test checks `docs/superpowers/results/2026-12-07-v268-protected-inventory.json`** as well as `tests/.audit-keep.toml`: `tests/dev/test_audit_inventory.py` fails on a row whose test is gone. Drop the row by hand; `[renamed]` only when a live test carries the same guard. V280-21's gate also asks for proof that production has an Alpaca key, read from `fallback_rate`, never from the key. `tests/test_config_v280_keys.py::REMOVED` (V280-22) lists the removed switches that were in `V280_DEFAULTS`. The writers' prototype runs did not include the goldens of parts 2 and 3 for V280-19..23.

**Part 7 writer (controller accepted 2026-12-29):** Phases 15-16; **part 8 numbers its phases from 17.** V280-28 split: 28b drops the inert pins, which must go before V280-29 removes the setting. **Any push to `main` deploys, by any session.** Merge Group 1 from its worktree only when release A is about to be asked for (V280-30 Step 1), or another session's push ships it without the go-ahead. `shadow_log.append` has no live caller today; it stays (call 5).

**Part 6 writer (controller accepted 2026-12-29):** Phases 13-14. V280-26 split: 26b is the plan-text re-anchoring. **Admin tests with the layer on and the refresher off** describe a state production cannot reach after V280-27; they patch `admin_refresh.refresher_on` to False until V280-38 and V280-39 delete those branches together with the tests. V280-27 keeps `_pin_admin_refresher_off` and pins `MARKETDATA_LAYER` in it; V280-35 deletes it. From V280-27 on, turning the refresher off by setting means `MARKETDATA_LAYER=off`, which turns the shared layer off for the bot too; the runbook prefers an image rollback. `AGENTS.md` has 126 bytes left under its cap, counted with LF line endings (`wc -c` on a Windows checkout reads higher).

**Part 8 writer (controller accepted 2026-12-30):** Phases 17-18; **part 9 numbers its phases from 19.** V280-33 split: V280-33 is the test seam and needs V262-26b merged only; V280-33b removes the switch and carries the full gate (second half of January 2027 at the earliest). V280-34 needs V280-33, not V280-33b, and appends its marker to the existing `pytestmark` list of `tests/marketdata/test_fetch_parity.py`. The writer ran one small prototype file; the scanning, planning and discord suites run first in V280-33 Step 6.

**Part 10 writer (controller accepted 2026-12-31):** Phases 21-22; **part 11 numbers its phases from 23.** The file reached its line cap, so V280-39b, V280-40 and V280-41 moved to part 11; part 10's header rules bind it. V280-37, 38 and 39 split. Beyond the first ledger: V280-38 deletes `tape_cache.py` and the setting `TAPE_STALE_FALLBACK_S` (its only reader goes); V280-39b deletes `peek_cached_batch_price`, `warm_batch_price_cache_background` and `prefetch_prices`, which have no product caller after V280-39. Left in place although unused: `Asker.ADMIN_DASHBOARD`, `QUOTE_MAX_AGE_DASHBOARD_S`, the frontend's `'stale'` and `'off'` cases, the `strict=False` default of `metrics_and_correlation`. `app._live_daily` still refreshes its daily file on a request, which is today's production path. Only the risk test conversion (V280-38b) was prototyped; the corrected correlation assertion was not re-run, and no removal was applied.

**Part 11 writer (controller accepted 2026-12-31):** Phases 23-24, no split. `tests/admin_snapshots/test_file_producer_parity.py::same_currency` asserts the layer is `off`; that is a precondition, not a comparison, in a v204 test: V280-35b deletes the line and V280-40 Step 1 stops if it is still there. V280-37 changes `tests/test_config_v280_keys.py` because it deletes `async_mode.reset_warned` and `async_mode.log`. `admin_refresh.py` keeps its `config` import. V280-40 also removes pins from tests that only have "parity" in their name; v280's own parity files stay unedited. A removal whose date has not come ships in a later release by repeating V280-41 Steps 2-9, and `/close-out` waits for it. V280-41 Step 10 asks the partner when the old `.env` keys may go. Prototyped on a scratch copy without parts 1-10: most of V280-39b, and the V280-40 pin script (parse check only).

**Part 9 writer (controller accepted 2026-12-31):** Phases 19-20; V280-34 and V280-35 split. V280-34 leaves the root pin `"off"`; **V280-34b flips it, and V280-35b (not V280-35) deletes `_pin_admin_refresher_off`** and the assertion in `same_currency`. **V280-14 corrected by the controller:** its fixture stored no quote currencies, so the goldens would have held 49 of 72 amounts as `null`. It now stores them, sorts two order-free chart lists of `analytics_exit_quality`, and Step 6 checks the amounts; recorded twice on a scratch copy without V280-1..13 merged. `BUDGETS` rises by statements only: `trades` and `trades_open` 3 to 5, `calendar_month` 2 to 3. V280-35b deletes `test_current_price_stale_flag_is_true_for_a_fallback_price`; the door never serves such a price. Behind a dead proxy six short-lane tests in `tests/scanning/` fail, on the unmodified tree too: they reach Yahoo, and fixing them is a follow-up. Not run: any part 9 step on a tree with parts 1-8 or V262-26b, and the admin suites behind a dead proxy.

### Production read-back

Filled by V280-1 (values, set-since, rollbacks, deploy times).

### Skipped removals

One line per closed gate: switch, failed check, earliest date.

## Task ledger

`cfg` = `swingbot/config.py` + `.env.example`. Every removal also edits `docs/deploy/DEPLOY_HETZNER.md` (table row,
runbook) and follows § Removal checklist. C create, M modify, D delete.

### Group 1: buildable now

| ID | Title | Part | Model | Files | Creates for later tasks | Gate / needs |
|---|---|---|---|---|---|---|
| V280-1 | Production read-back: switch values, set-since, deploys | 1 | sonnet | M this index (`## Handoff` § Production read-back) | a table `Key / Value / Live since / Rollback in 14 days` for the eight G3 keys and the fourteen G4 switches, and a list `bot version / deployed at (UTC)` since 2026-12-01; read-only via `prod-inspector`, run by the controller | start gate (v281) |
| V280-2 | The rule for removed keys in the VM `.env` | 1 | haiku | M `docs/deploy/DEPLOY_HETZNER.md` | section `### Settings removed by v280` under § Rolling back, with the table `Key / Keep in the VM .env as / Removed by` (empty), the rule (keys stay until no pre-v280 image is a rollback target, because `rollback_code.sh` never touches `.env`) and the later clean-up step through `mirror-prod` | start gate |
| V280-3 | Delete `DD_THROTTLE_ENABLED`; pin that live sizing takes no throttle | 1 | sonnet | M cfg, M `swingbot/admin/guide/live_rules.py`, M `docs/guide/08-sizing-risk.md`, M `tests/admin/test_guide_rules.py`, M `docs/deploy/DEPLOY_HETZNER.md`, M `docs/guide/12-glossary.md`, M `tests/admin/test_guide_chapter_text.py`, C `tests/planning/test_live_sizing_no_throttle.py` | — (the pin: with any drawdown in the balance history, `account._edge_risk_pct` and the sized position are equal, and `effective_risk_pct` receives no `throttle_mult`) | V280-2 |
| V280-4 | Delete `EXTENDED_HOURS_EXIT_CHECK` | 1 | haiku | M cfg, M `tests/infra/test_config_flags.py`, M `tests/planning/test_near_stop_event.py`, M `tests/planning/test_plan_manager_feed.py`, M `docs/claude/known-traps.md`, M `docs/deploy/DEPLOY_HETZNER.md` | — | V280-3 |
| V280-5 | Delete `SCALE_OUT_ENABLED` and `ScanParams.scale_out_enabled` | 1 | sonnet | M cfg, M `swingbot/scan_params.py`, M `swingbot/core/backtesting/arms/reachability.py`, M `swingbot/admin/guide/live_switches.py`, M `tests/admin/test_guide_switches.py`, M `tests/admin/test_guide_chapter_text.py`, M `tests/infra/test_config_flags.py`, M `docs/deploy/DOCKER.md`, M `docs/claude/architecture.md`, M `docs/features/features-plan-engine.md`, M `docs/deploy/DEPLOY_HETZNER.md` | — | V280-4 |
| V280-6 | Hide the three `*_RESEARCH_MODE` keys from the Settings page | 1 | sonnet | M `swingbot/config.py`, M `swingbot/admin/api_v1/system.py`, M `tests/admin/test_api_v1_system_settings.py` | `config.Field.hidden: bool = False`; `_settings_document` skips hidden fields and a section left empty; save, import, export and `knobs.parse_knob` keep them | V280-5 |
| V280-7 | Test pins for the G3 keys, and the parity helper | 1 | sonnet | M `tests/conftest.py`, C `tests/parity.py`, C `tests/dev/test_parity_helper.py` | conftest pins at today's defaults: `DAILY_DELTA_FETCH`, `PLAN_REBUILD_ENABLED`, `TAPE_SHARED_ENABLED` False; `STREAM_MONITOR`, `ALERT_EARLY_POST`, `ANALYSIS_CACHE`, `MARKETDATA_ASYNC` `"off"` (`MARKETDATA_LAYER` is pinned already). `parity.PRODUCTION: dict[str, object]` (attr → production value, the fourteen G4 switches); `parity.pin_production(monkeypatch, **over) -> None` (schema default for every non-sensitive field outside the Database and Discord sections, then `PRODUCTION`, then `over`; `BEAR_REGIME_MODE`, `STALE_FRAME_GUARD` and `FRESHNESS_BY_DATE` keep conftest's `off` pin unless `over` sets them; an attr no longer in `FIELDS` is skipped); `parity.assert_golden(path: Path, payload) -> None`; `parity.write_golden(path: Path, payload, *, guards: tuple[str, ...]) -> None` (refuses an existing file, and a guard no longer in `FIELDS`) | V280-6 |
| V280-8 | Eight defaults become production's value | 1 | sonnet | M cfg, M `tests/test_config_v171_keys.py`, M `tests/test_config_v262_keys.py`, M `tests/test_config_v263_keys.py`, M `tests/analysis_cache/test_structure_cache.py`, C `tests/test_config_v280_keys.py`, M `docs/deploy/DEPLOY_HETZNER.md`, M `docs/claude/known-traps.md` | `tests/test_config_v280_keys.py::V280_DEFAULTS: dict[str, str]` (the eight; each removal deletes its row) | V280-1 values equal the target; V280-7 |
| V280-9 | Plan-engine parity: a fake scan, LONG and SHORT | 2 | opus | C `tests/scanning/parity_scan.py`, C `tests/scanning/test_plan_engine_parity.py` | `parity_scan.run_parity_scan(monkeypatch, *, quotes="confirmed", plan_failure=False) -> dict` with keys `plans`, `sizes`, `trades`, `embeds`, `simple_embeds`, `dropped`; base lane (both directions) and SHORT lane; `quotes` is `"confirmed"` or `"unconfirmed"` | V280-7 |
| V280-9b | Freeze the scan golden and prove it is sensitive | 2 | opus | M `tests/scanning/parity_scan.py`, M `tests/scanning/test_plan_engine_parity.py`, C `tests/scanning/golden/plan_engine_parity.json` | `python -m tests.scanning.parity_scan --record`; `parity_scan.GOLDEN`, `RECORD_ENV`, `GUARDS` | V280-9 |
| V280-10 | Pin both halves of the failed-build path | 2 | sonnet | C `tests/scanning/test_no_plan_fallback.py` | tests only: confirmed price → dropped as `rebuild:no_plan`, nothing stored or posted; unconfirmed price → posts the scenario's numbers, no `plan_id`, no issue-time heat gate; LONG and SHORT | V280-9 |
| V280-11 | Manager parity: one scripted session | 2 | opus | C `tests/planning/parity_session.py`, C `tests/planning/test_parity_manager_session.py` | `parity_session.run_session(monkeypatch) -> dict` with keys `events`, `plans`, `demand`, `notices`, `trades`, `balance`: scripted clocks over pre-market, regular, after-hours, pause and closed, LONG and SHORT, through `run_manager_tick`, `last_poll_demand` and `run_notice_sweep` | V280-7 |
| V280-11b | Freeze the session golden and prove it is sensitive | 2 | opus | M `tests/planning/parity_session.py`, M `tests/planning/test_parity_manager_session.py`, C `tests/planning/golden/manager_session.json` | `python -m tests.planning.parity_session --record`; `parity_session.GOLDEN`, `RECORD_ENV`, `GUARDS` | V280-11 |
| V280-12 | Posting parity: the scheduled tick and the admin's scan | 3 | opus | C `tests/scanning/test_posting_parity.py`, C `tests/scanning/golden/posting_parity.json` | goldens: an early-post scan and an end-of-scan pass (posts, order, rebuild stats) over `parity_scan` | V280-9 |
| V280-12b | Stream and tape parity | 3 | opus | C `tests/commands/test_stream_tape_parity.py`, C `tests/commands/golden/stream_tape_parity.json` | golden: a stream touch waking the monitors in the bot role, nothing in the admin role; a tape tick and the tape route's body | V280-9, V280-12 |
| V280-13 | Fetch parity: recorded provider responses | 3 | opus | C `tests/marketdata/test_fetch_parity.py`, C `tests/marketdata/golden/fetch_parity.json` | golden: frame digests and the provider asks, once per symbol and sorted, for eligible, ineligible, keyless and breaker-open symbols, cold and delta crawl, layer on with an in-memory store (no Postgres), analysis cache on (cold, then warm) | V280-7 |
| V280-14 | Admin goldens in production mode | 3 | opus | C `tests/admin_perf/production_mode.py`, C `tests/admin_perf/test_production_mode_goldens.py`, C `tests/admin_perf/golden_prod/` (one JSON per endpoint, plus the tape and risk routes) | fixture `production_mode` (all three `ADMIN_*` and `MARKETDATA_LAYER` on, snapshot listener connected, stored quotes and FX seeded); the frozen `golden/` files stay untouched | V280-7 |
| V280-15 | Manager clock seam: `_tick_session` | 4 | opus | M `swingbot/core/planning/plan_manager.py`, M `tests/helpers.py`, M every test file that pins `INTRADAY_RTH_ONLY` False (`git grep`; 24 on 2026-12-29, 20 of them swept) | `plan_manager._tick_session(now) -> bool or None` (None = the manager sleeps; else whether `now` counts as the regular session), the only reader of the switch; `tests.helpers.always_open_manager(monkeypatch) -> None` patches it to True | V280-11 |
| V280-16 | Tests stop using `PLAN_ENGINE_V2` off and shadow | 4 | sonnet | M `tests/helpers.py`, M every test file with an off or shadow pin (`git grep`; 23 on 2026-12-29, 17 of them edited), not `tests/scanning/test_cutover.py`, `tests/admin/test_guide_switches.py`, `tests/test_config_fvg_mode.py` | `tests.helpers.no_v2_plan(monkeypatch) -> None` (patches `analyze.attach_plan_v2` to leave `plan_v2` None); shadow pins become `on`; tests that only prove shadow or off behaviour are listed for V280-28 | V280-15 |
| V280-17 | Rebuild seam: tests run with the rebuild on | 4 | sonnet | M `tests/conftest.py`, M `pytest.ini`, M `tests/scanning/test_requote.py`, M `tests/scanning/test_requote_stale.py`, M `tests/scanning/test_scan_rebuild_wiring.py`, M `tests/scanning/test_short_lane_rebuild.py`, M `tests/scanning/test_stale_label_after_refetch.py`, M the V280-9 and V280-12 tests and four more scan files (marker), M `tests/scanning/test_kill_split.py`, C `tests/scanning/test_requote_seam.py` | conftest pins `PLAN_REBUILD_ENABLED` True; autouse fixture `_no_requote` patches `requote._wants_quote` to False (items pass through unquoted); marker `real_requote` opts out | V280-16, V280-12 |
| V280-18 | Analysis-cache seam: tests run with the cache on | 4 | sonnet | M `tests/conftest.py`, M `tests/analysis_cache/test_analysis_cache_wiring.py` | conftest pins `ANALYSIS_CACHE` `"on"`; autouse fixture `_fresh_structure_cache` clears `structure.STRUCTURE_CACHE` before each test when the module is loaded | V280-17 |
| V280-19 | Remove `INTRADAY_MANAGER_V2` | 5 | sonnet | M cfg, M `swingbot/core/planning/plan_manager.py`, M `swingbot/commands/scanning/loops.py` (docstring), M tests with the pin, M `docs/deploy/DOCKER.md`, M `docs/claude/architecture.md`, M `docs/features/features-plan-engine.md` | `last_poll_demand()` and `last_poll_check_errors()` keep the `_MANAGER is None` answer | gate; V280-11 |
| V280-20 | Remove `INTRADAY_RTH_ONLY` | 5 | sonnet | M cfg, M `swingbot/core/planning/plan_manager.py`, M `swingbot/core/market/session.py` (comment), M `swingbot/core/analytics/override_verdict.py`, M tests with a True pin, M `docs/claude/known-traps.md` | `_tick_session(now)` = None outside `_poll_window(now)`, else `is_regular_session(now)` | gate; V280-15 |
| V280-21 | Remove the `ALPACA_ENABLED` flag check | 5 | opus | M cfg, M `swingbot/core/marketdata/providers/router.py`, M `swingbot/core/marketdata/daily_delta.py`, M `swingbot/core/marketdata/data_store.py`, M `swingbot/admin/api_v1/risk.py`, M `swingbot/core/analytics/fingerprints.py`, D `tests/marketdata/test_alpaca_killswitch.py` (keyless cases move to `test_provider_router.py`), M tests with the pin | keyless, ineligible and breaker-open symbols still go to yfinance; `router.stats()["enabled"]` and the Risk payload's `enabled` = `bool(config.ALPACA_API_KEY_ID)`; `ALPACA_ENABLED` leaves `fingerprints.CONFIG_KEYS` | gate; V280-13 |
| V280-22 | Remove `TAPE_SHARED_ENABLED` | 5 | sonnet | M cfg, M `swingbot/commands/scanning/loops.py`, M `swingbot/admin/api_v1/market.py`, M `frontend/src/app/api/models.ts` (comment), M `tests/admin/test_api_v1_tape.py`, M `tests/commands/test_tape_feed_loop.py`, M `tests/commands/test_tape_feed_overnight.py` | `_tape_shared()` = `config.MARKETDATA_LAYER == "on"` | gate; V280-12 |
| V280-23 | Remove `PLAN_REBUILD_ENABLED` | 5 | sonnet | M cfg, M `swingbot/core/scanning/requote.py`, M `swingbot/core/scanning/scan_run.py`, M `tests/conftest.py`, M the five rebuild test files of V280-17 | `Requote` has no `enabled`; `_stamp_persist_age`, `_trade_quote` and `_rebuild_stats` test `requote is None` only | gate; V280-17 |
| V280-24 | Remove `ANALYSIS_CACHE` | 6 | sonnet | M cfg, M `swingbot/core/scanning/structure.py`, M `swingbot/core/scanning/scan_run.py`, M `tests/conftest.py`, M `tests/analysis_cache/`, D `scripts/perf/analysis_cache_soak_report.py`, M `docs/claude/known-traps.md`, M `AGENTS.md`, M `swingbot/core/scanning/short_run.py`, D `tests/scripts/test_analysis_cache_soak_report.py`, M `docs/deploy/DEPLOY_HETZNER.md`, M `tests/test_config_v280_keys.py` | `structure.live_cache() -> StructureCache` replaces `analysis_cache_mode` and `cache_for_mode`; telemetry's cache mode field keeps the value `"on"` | gate; V280-18 |
| V280-25 | Remove `ADMIN_STORE_SNAPSHOT` | 6 | sonnet | M cfg, M `swingbot/admin/api_v1/conditional.py`, M `swingbot/admin/events/snapshot_listener.py`, M `swingbot/core/infra/store_snapshot.py`, M `tests/admin_perf/`, M `tests/test_config_v218_keys.py`, M `docs/claude/architecture.md`, M `tests/admin/test_snapshot_listener.py`, M `tests/admin_snapshots/test_prebuilt_switch.py`, M `docs/deploy/DEPLOY_HETZNER.md`, M `tests/test_config_v280_keys.py` | `store_snapshot.enabled()` = `store_generation.connected()`; the runbook's same-`VERSION.json` remedy becomes "bump `VERSION.json`" | gate; V280-14 |
| V280-26 | Remove `ADMIN_PREBUILT_VIEWS` | 6 | sonnet | M cfg, M `swingbot/core/analytics/fingerprints.py`, M `swingbot/core/analytics/prebuilt_views.py`, M `swingbot/admin/api_v1/` (`cancel_precision.py`, `conditional.py`, `equity.py`, `prebuilt_read.py`), M `swingbot/refresher/snapshot_job.py`, M `tests/admin_perf/`, M `tests/admin_snapshots/`, M `swingbot/admin/api_v1/analytics.py`, M `swingbot/core/analytics/admin_snapshots.py` (docstring), M `tests/admin/test_api_v1_cancel_precision.py`, M `tests/test_config_v280_keys.py`, M `tests/test_config_v281_keys.py`, M `docs/deploy/DEPLOY_HETZNER.md` | `fingerprints.prebuilt_on` is gone; `HEAP_TRIM` (v281) follows `ADMIN_SLOW_REQUEST_MS` | gate; V280-25 |
| V280-26b | Re-anchor the plans of v272 and v279 | 6 | sonnet | M v279 `_0-index` and `_1-server-core`, M v272 `_0-index` and `_1-config-roles` (each only while unmerged) | their Admin UI fields follow `HEAP_TRIM`, or `ADMIN_SLOW_REQUEST_MS` once that is gone | V280-26 |
| V280-27 | Remove the `ADMIN_REFRESHER` switch | 6 | sonnet | M cfg, M `swingbot/core/marketdata/shared/admin_refresh.py`, M `swingbot/refresher/loop.py` (comment), M `scripts/dev/time_admin_routes.py`, M `docker-compose.yml` (comment), M tests with the pin, M `tests/test_config_v201_keys.py`, M `docs/deploy/DEPLOY_HETZNER.md`, M `tests/test_config_v280_keys.py` | `refresher_on()` = `config.MARKETDATA_LAYER == "on"`; `tests/admin/conftest.py::_pin_admin_refresher_off` keeps its name and pins `MARKETDATA_LAYER` `"off"` | gate; V280-14, V280-26 |
| V280-28 | Collapse the `PLAN_ENGINE_V2` read sites | 7 | opus | M `swingbot/core/scanning/` (`analyze.py`, `plan_table.py`, `alert_embeds.py`, `qualify.py`, `scan_run.py`, `short_run.py`, `outlook_run.py`), M `swingbot/core/infra/notifier.py`, M `swingbot/core/planning/rebuild.py`, M `swingbot/commands/scanning/loops.py` (docstring), M nine test files (delete shadow and off tests) | no reader of `config.PLAN_ENGINE_V2` outside `scan_params.py` and the guide; every `plan is None` and `plan_v2 is None` fallback stays | gate; V280-9, V280-10, V280-12, V280-16 |
| V280-28b | Drop the plan-engine pins that no longer do anything | 7 | sonnet | M every test file with an `"on"` pin (`git grep`; 48 on 2026-12-29), M `tests/helpers.py` | no test sets `config.PLAN_ENGINE_V2`; `no_v2_plan` only patches `analyze.attach_plan_v2` | V280-28 |
| V280-29 | Remove the `PLAN_ENGINE_V2` setting and the shadow parity report | 7 | sonnet | M cfg, M `swingbot/scan_params.py`, M `swingbot/core/backtesting/arms/reachability.py`, M `swingbot/admin/guide/live_switches.py`, M `docs/guide/07-trade-plan.md`, D `scripts/reports/shadow_parity_report.py`, D `tests/scripts/test_shadow_parity_report.py`, M `.claude/settings.json` (its permission line), M `CLAUDE.md`, M `AGENTS.md`, M `docs/deploy/DOCKER.md`, M `docs/claude/architecture.md`, M `docs/claude/known-traps.md`, M `docs/features/features-plan-engine.md`, M `swingbot/core/backtesting/shadow_log.py` (docstrings), M key and guide tests | `ScanParams.plan_engine_v2` is gone | V280-28b |
| V280-30 | Release A | 7 | sonnet | M `VERSION.json`, M `swingbot/admin/version_history.json`, M `docs/deploy/DEPLOY_HETZNER.md`, M this index `## Handoff` | bot patch; leftover sweep (`git grep` per removed key), guide sources check, every parity file green, partner go-ahead, deploy, first full session read back | every Group 1 task merged or in § Skipped removals |

### Group 2: waits for a date or for v262

| ID | Title | Part | Model | Files | Creates for later tasks | Gate / needs |
|---|---|---|---|---|---|---|
| V280-31 | Remove `STREAM_MONITOR` | 8 | sonnet | M cfg, M `swingbot/commands/scanning/stream_monitor.py`, M `swingbot/core/marketdata/stream_watch.py`, M `tests/conftest.py`, M `tests/commands/test_stream_monitor.py`, M `tests/marketdata/test_stream_watcher_conn.py`, M `tests/test_config_v263_keys.py`, M `docs/deploy/LIFECYCLE_NOTIFICATIONS.md`, M `docs/claude/known-traps.md`, M `docs/claude/architecture.md`, M `AGENTS.md` | the stream runs in the bot container only (`config.PROCESS_ROLE == "bot"`) | gate, from 2026-12-31; V280-12 |
| V280-32 | Remove `ALERT_EARLY_POST` and its coupling | 8 | sonnet | M cfg (help of `ALERT_SIMPLE_FIRST` and `HEAT_EARLY_RESERVE_PCT`; `warn_simple_first_without_early` deleted), M `swingbot/core/scanning/scan_run.py`, M `tests/conftest.py`, M `tests/scanning/test_early_post_scan.py`, M `tests/test_config_v259_keys.py`, M `tests/test_config_v263_keys.py`, M `tests/test_config_v273_keys.py`, M `docs/claude/known-traps.md`, M `AGENTS.md` | `_early_reserve_cap(early_post_wake)` is None only without a wake; end-of-scan posting stays for the admin scan, `!check`, `/scan` and the recap; `ALERT_SIMPLE_FIRST` follows `HEALTH_ALERT_AFTER_FAILURES` | gate, from 2026-12-31; V280-31 |
| V280-33 | Delta-crawl seam: tests run with the delta crawl on | 8 | opus | C `tests/scanning/test_daily_delta_seam.py`, M `tests/conftest.py`, M `pytest.ini`, M `tests/scanning/test_crawl_delta_path.py`, M `tests/scanning/test_delta_async.py`, M `tests/scanning/test_frames_async.py`, M `tests/scanning/test_engine_v2_plans.py`, M `tests/planning/test_plan_manager_cached_frames.py`, M `tests/marketdata/test_fetch_parity.py` (marker), M `docs/claude/known-traps.md` | autouse fixture `_no_daily_delta(request, monkeypatch)`; marker `real_daily_delta` opts out; the root pin becomes True | release A; V262-26b merged; V280-13 |
| V280-33b | Remove `DAILY_DELTA_FETCH` and the old crawl | 8 | opus | M cfg, M `swingbot/core/scanning/fetch.py`, M `swingbot/core/planning/plan_manager.py`, M `swingbot/commands/scanning/loops.py`, M `scripts/dev/record_scan_fixture.py`, M `tests/conftest.py`, M `tests/scanning/test_crawl_delta_path.py`, M `tests/commands/test_daily_reanchor_loop.py`, M `tests/planning/test_plan_manager_cached_frames.py`, M `tests/test_config_v171_keys.py`, M `tests/test_config_v280_keys.py`, M `tests/.audit-keep.toml`, M the v268 protected inventory, M `docs/claude/known-traps.md`, M `docs/claude/architecture.md` | `_crawl_latest_data` always takes `_crawl_delta`; `_manager_daily` keeps its download fallback for a missing shared frame | gate: V262-26b deployed + 14 days; V280-33 |
| V280-34 | Layer seam: a shared layer over a store that keeps nothing | 9 | opus | C `tests/marketdata_passthrough.py`, C `tests/marketdata/test_marketdata_passthrough.py`, M `tests/conftest.py`, M `pytest.ini`, M the four part-3 parity test files and the store tests (marker) | `marketdata_passthrough.install(monkeypatch) -> None` (layer reads call their fetch directly; leases, budget, counters, backoff store and tape demand touch no Postgres); autouse fixture `_marketdata_passthrough`; marker `real_marketdata_layer` opts out; the root pin stays `"off"` | V262-26b deployed; V280-33 |
| V280-34b | Layer seam: the suite runs with the layer on | 9 | opus | M `tests/conftest.py`, M `docs/claude/known-traps.md`, M `tests/marketdata/test_marketdata_passthrough.py`, M the ten pinned test files, M the repaired test files | root pin `"on"`; `test_provider_router.py::_tokens(monkeypatch, n)`; the admin fixtures pin `"off"` themselves until V280-35b | V280-34 |
| V280-35 | Layer seam: the frozen admin goldens are served from stored values | 9 | opus | M `tests/admin/conftest.py`, C `tests/admin/test_market_door.py`, M `tests/live_api/conftest.py`, M `tests/admin_perf/` (conftest, `golden_book.py`, six test files), M `tests/admin_snapshots/golden_book.py` | fixture `market_door(prices: dict[str, float], frames: dict) -> None` seeds what `market_values` and `freshness.page_daily(read_only=True)` read; `golden_book.store_views(*keys)` | V280-34b, V280-14 |
| V280-35b | Layer seam: the admin tests and the snapshot goldens read stored values | 9 | opus | M `tests/admin/conftest.py`, M ten `tests/admin` files, M `tests/admin_snapshots/golden_book.py`, M `tests/admin_snapshots/test_file_producer_parity.py`, M `tests/admin_snapshots/test_risk_route.py`, M `tests/admin_market/conftest.py` (comment) | `_pin_admin_refresher_off` is gone; no admin fixture pins the layer; `test_api_v1_trades.py::QUOTE_FIELDS` | V280-35 |
| V280-36 | Collapse the layer's callers in the bot | 10 | opus | M `swingbot/core/market/events.py`, M `swingbot/core/planning/plan_manager.py`, M `swingbot/core/scanning/execution_embeds.py`, M `swingbot/commands/scanning/loops.py`, M their tests | `_legacy_price_batch`, `_legacy_live_price_batch` and `_count_legacy` are gone | gate; V280-35b |
| V280-37 | The layer, the budget and the router have one mode | 10 | opus | M `swingbot/core/marketdata/` (`data_refresh.py`, `data_store.py`, `async_mode.py`, `yf_safe.py`, `yf_backoff.py`, `providers/router.py`, `shared/layer.py`, `shared/budget.py`, `shared/counters.py`, `shared/tape.py`), M `tests/marketdata_passthrough.py`, M their tests | modes `off` and `count` are gone; the counter store stays; `async_mode.effective_mode()` reads `MARKETDATA_ASYNC` only | V280-36 |
| V280-37b | `data.py` reads through the layer only | 10 | opus | M `swingbot/core/marketdata/data.py`, M its tests, M `tests/.audit-keep.toml`, M the v268 protected inventory | live prices, names and currencies have one path | V280-37 |
| V280-38 | The tape, the stored views and the money helpers read stored values only | 10 | opus | M `swingbot/admin/api_v1/` (`analytics.py`, `benchmark.py`, `market.py`, `market_updates.py`, `money.py`), M `benchmark_view.py`, D `swingbot/admin/tape_cache.py`, M cfg (`TAPE_STALE_FALLBACK_S` removed), M their tests | `TAPE_STALE_FALLBACK_S` joins `REMOVED` | V280-35b, V280-37b |
| V280-38b | Risk and Trades answer from the snapshot and the door only | 10 | opus | M `swingbot/admin/api_v1/risk.py`, M `swingbot/admin/api_v1/trades.py`, M their tests | no `refresher_on()` or `layer_on()` call under `swingbot/admin/api_v1/`; test fixture `computed_risk` | V280-38 |
| V280-39 | The dashboard, the watchlist and the snapshot reader have one path | 10 | opus | M `swingbot/admin/` (`app.py`, `dashboard.py`, `queries.py`, `watchlist_rows.py`, `freshness.py`, `market_values.py`), M their tests | `freshness.layer_on` is gone | V280-38b |
| V280-39b | The refresher and the analytics bodies have one path | 11 | opus | M `swingbot/core/analytics/` (`page_bodies.py`, `prebuilt_views.py`, `risk_payload.py`, `risk_read_model.py`), M `swingbot/refresher/` (`loop.py`, `snapshot_job.py`), M `swingbot/commands/scanning/ops_watch.py`, M `swingbot/core/marketdata/shared/admin_refresh.py`, M `swingbot/core/marketdata/data.py` (three helpers without a caller), M `docs/deploy/DEPLOY_HETZNER.md`, M `docker-compose.yml` (comment), M their tests | `admin_refresh.refresher_on` is gone | V280-39 |
| V280-40 | Remove the `MARKETDATA_LAYER` setting | 11 | sonnet | M cfg (help of `MARKETDATA_ASYNC`), M `tests/conftest.py`, M `tests/test_config_v171_keys.py`, M `tests/test_config_v280_keys.py`, M `scripts/dev/time_admin_routes.py`, M `docs/deploy/DEPLOY_HETZNER.md`, M `docs/claude/known-traps.md`, M `docs/claude/architecture.md`, M `AGENTS.md` | — | V280-39b |
| V280-41 | Release B | 11 | sonnet | M `VERSION.json`, M `swingbot/admin/version_history.json`, M `docs/deploy/DEPLOY_HETZNER.md`, M this index `## Handoff` | bot patch; § Skipped removals retried or carried over; sweep, partner go-ahead, deploy, session read-back; the later `.env` clean-up is put to the partner as a dated follow-up | every Group 2 task merged or skipped |

## Context refs

```text
V280-1 | part: 1 | code: docs/deploy/DEPLOY_HETZNER.md | spec: Goals; Switch list for step 2 | needs: -
V280-2 | part: 1 | code: docs/deploy/DEPLOY_HETZNER.md, scripts/ops/rollback_code.sh | spec: Constraints | needs: -
V280-3 | part: 1 | code: swingbot/config.py::_cast, .env.example, swingbot/core/planning/account.py::_edge_risk_pct, swingbot/core/edge/sizing.py::effective_risk_pct, swingbot/core/edge/throttle.py::current_throttle, swingbot/admin/guide/live_rules.py, docs/guide/08-sizing-risk.md, tests/admin/test_guide_rules.py, +tests/planning/test_live_sizing_no_throttle.py | spec: Why; Decisions (partner, 2026-12-21); Goals | needs: V280-2
V280-4 | part: 1 | code: swingbot/config.py::_cast, .env.example, tests/infra/test_config_flags.py::test_v70_extended_hours_fields_exist_with_documented_defaults, docs/claude/known-traps.md | spec: Goals | needs: V280-2, V280-3
V280-5 | part: 1 | code: swingbot/scan_params.py::ScanParams, swingbot/core/backtesting/arms/reachability.py, swingbot/admin/guide/live_switches.py, .env.example, tests/infra/test_config_flags.py::test_flags_default_to_fully_live, tests/infra/test_scan_params_coverage.py, tests/admin/test_guide_switches.py, tests/admin/test_guide_chapter_text.py | spec: Why; Goals | needs: V280-2, V280-4
V280-6 | part: 1 | code: swingbot/config.py::Field, swingbot/admin/api_v1/system.py::_settings_document, swingbot/admin/api_v1/system.py::_effective_form, swingbot/admin/helpers.py::_build_env_text, swingbot/core/backtesting/arms/knobs.py::parse_knob, tests/admin/test_api_v1_system_settings.py::test_every_configured_field_is_present | spec: Goals | needs: V280-5
V280-7 | part: 1 | code: tests/conftest.py::_pin_dotenv_settings, tests/conftest.py::_repin_dotenv_settings, swingbot/config.py::Field, tests/admin_perf/record_golden.py, +tests/parity.py, +tests/dev/test_parity_helper.py | spec: Goals; Constraints | needs: V280-1, V280-6
V280-8 | part: 1 | code: swingbot/config.py::_cast_mode, .env.example, tests/test_config_v171_keys.py, tests/test_config_v262_keys.py, tests/test_config_v263_keys.py, tests/analysis_cache/test_structure_cache.py, swingbot/core/marketdata/async_mode.py::effective_mode, docs/deploy/DEPLOY_HETZNER.md, +tests/test_config_v280_keys.py | spec: Goals; Constraints | needs: V280-1, V280-7
V280-9 | part: 2 | code: tests/scanning/test_scan_rebuild_wiring.py::_scan_env, tests/scanning/test_scan_rebuild_wiring.py::test_main_scan_posts_only_the_rebuilt_plan, tests/scanning/test_engine_v2_plans.py::_structured_df, tests/scanning/conftest.py::stub_batch_fetch, tests/scanning/test_short_lane_rebuild.py, swingbot/core/scanning/scan_run.py::_sync_run_scan, swingbot/core/scanning/short_run.py::_alert_for, +tests/scanning/parity_scan.py, +tests/scanning/test_plan_engine_parity.py | spec: Constraints; Goals | needs: V280-7
V280-9b | part: 2 | code: +tests/scanning/parity_scan.py, +tests/scanning/test_plan_engine_parity.py, +tests/scanning/golden/plan_engine_parity.json | spec: Constraints; Goals | needs: V280-9
V280-10 | part: 2 | code: swingbot/core/planning/rebuild.py::_rejection, swingbot/core/planning/rebuild.py::rebuild_before_post, swingbot/core/scanning/analyze.py::attach_plan_v2, swingbot/core/scanning/scan_run.py::_issue_blocked, swingbot/core/scanning/plan_table.py::plan_numbers_for_display, tests/scanning/test_cutover.py, +tests/scanning/test_no_plan_fallback.py | spec: Switch list for step 2; Follow-ups (not this spec) | needs: V280-9
V280-11 | part: 2 | code: swingbot/core/planning/plan_manager.py::PlanManager.poll, swingbot/core/planning/plan_manager.py::_poll_window, swingbot/core/planning/plan_manager.py::run_manager_tick, swingbot/core/planning/plan_manager.py::last_poll_demand, swingbot/core/planning/plan_manager.py::run_notice_sweep, tests/fake_feed.py::FakePriceFeed, tests/planning/conftest.py, tests/planning/test_plan_manager_active.py::_active, +tests/planning/parity_session.py, +tests/planning/test_parity_manager_session.py | spec: Constraints | needs: V280-7
V280-11b | part: 2 | code: +tests/planning/parity_session.py, +tests/planning/test_parity_manager_session.py, +tests/planning/golden/manager_session.json | spec: Constraints | needs: V280-11
V280-12 | part: 3 | code: swingbot/core/scanning/requote.py::Requote, tests/scanning/test_early_post_scan.py::early, tests/scanning/test_early_post_scan.py::outbox, tests/scanning/test_early_post_scan.py::_run, swingbot/commands/scanning/stream_monitor.py::_active, swingbot/core/marketdata/stream_watch.py::_enabled_from_config, swingbot/commands/scanning/loops.py::tape_feed, swingbot/admin/api_v1/market.py::_tape_quotes, tests/commands/test_stream_monitor.py, tests/commands/test_tape_feed_loop.py, +tests/scanning/test_posting_parity.py, +tests/scanning/golden/posting_parity.json | spec: Constraints | needs: V280-7, V280-9
V280-12b | part: 3 | code: +tests/commands/test_stream_tape_parity.py, +tests/commands/golden/stream_tape_parity.json | spec: Constraints | needs: V280-9, V280-12
V280-13 | part: 3 | code: tests/marketdata/daily_fakes.py::Market, tests/marketdata/test_daily_delta_parity.py, tests/marketdata/test_alpaca_killswitch.py, swingbot/core/marketdata/providers/router.py::_active_provider, swingbot/core/marketdata/daily_delta.py::basis_for, swingbot/core/scanning/fetch.py::_crawl_latest_data, swingbot/core/scanning/structure.py::cache_for_mode, +tests/marketdata/test_fetch_parity.py, +tests/marketdata/golden/fetch_parity.json | spec: Constraints | needs: V280-7
V280-14 | part: 3 | code: tests/admin_perf/test_snapshot_goldens.py, tests/admin_perf/conftest.py::golden_seed, tests/admin_perf/conftest.py::snapshot_on, tests/admin_perf/golden_book.py, tests/admin_perf/record_golden.py, tests/admin_market/conftest.py::market, swingbot/core/marketdata/shared/admin_refresh.py::refresher_on, +tests/admin_perf/production_mode.py, +tests/admin_perf/test_production_mode_goldens.py | spec: Constraints | needs: V280-7
V280-15 | part: 4 | code: swingbot/core/planning/plan_manager.py::PlanManager.poll, swingbot/core/planning/plan_manager.py::_poll_window, tests/helpers.py, tests/planning/test_plan_manager_poll_window.py, tests/planning/test_plan_manager_session.py | spec: Constraints | needs: V280-11b
V280-16 | part: 4 | code: tests/helpers.py, swingbot/core/scanning/analyze.py::attach_plan_v2, tests/scanning/test_engine_v2_plans.py, tests/scanning/test_simple_alerts.py, tests/scanning/test_short_funnel.py, tests/scanning/test_short_alert_parity.py | spec: Constraints | needs: V280-15
V280-17 | part: 4 | code: tests/conftest.py::_pin_dotenv_settings, tests/conftest.py::_yf_fallback_session_open, pytest.ini, swingbot/core/scanning/requote.py::_wants_quote, swingbot/core/scanning/requote.py::Requote.iter_fresh, tests/scanning/test_requote.py, tests/scanning/test_short_lane_rebuild.py | spec: Constraints | needs: V280-7, V280-9b, V280-12, V280-16
V280-18 | part: 4 | code: tests/conftest.py::_pin_dotenv_settings, swingbot/core/scanning/structure.py::StructureCache.clear, swingbot/core/scanning/structure.py::cache_for_mode, tests/analysis_cache/test_analysis_cache_telemetry.py, tests/analysis_cache/test_analysis_cache_wiring.py | spec: Constraints | needs: V280-17
V280-19 | part: 5 | code: swingbot/core/planning/plan_manager.py::run_manager_tick, swingbot/core/planning/plan_manager.py::last_poll_demand, swingbot/core/planning/plan_manager.py::last_poll_check_errors, swingbot/core/planning/plan_manager.py::run_notice_sweep, tests/planning/test_trade_monitor_wiring.py, tests/planning/test_poll_demand.py, tests/infra/test_config_flags.py, .env.example | spec: Switch list for step 2; Constraints | needs: V280-1, V280-2, V280-11b
V280-20 | part: 5 | code: swingbot/core/planning/plan_manager.py::_poll_window, swingbot/core/planning/plan_manager.py::PlanManager.poll, swingbot/core/analytics/override_verdict.py, swingbot/core/market/session.py, tests/planning/test_plan_manager_poll_window.py, docs/claude/known-traps.md, .env.example | spec: Switch list for step 2; Constraints | needs: V280-2, V280-11b, V280-15
V280-21 | part: 5 | code: swingbot/core/marketdata/providers/router.py::_active_provider, swingbot/core/marketdata/providers/router.py::stats, swingbot/core/marketdata/daily_delta.py::basis_for, swingbot/core/marketdata/data_store.py::_intraday_provider, swingbot/admin/api_v1/risk.py::_data_sources_summary, swingbot/core/analytics/fingerprints.py, tests/marketdata/test_alpaca_killswitch.py, tests/infra/test_config_alpaca.py, tests/admin_snapshots/test_prebuilt_switch.py | spec: Switch list for step 2; Constraints | needs: V280-2, V280-13, V280-14
V280-22 | part: 5 | code: swingbot/commands/scanning/loops.py::tape_feed, swingbot/admin/api_v1/market.py::_tape_shared, tests/admin/test_api_v1_tape.py, tests/commands/test_tape_feed_loop.py, .env.example | spec: Switch list for step 2; Constraints | needs: V280-2, V280-8, V280-12b
V280-23 | part: 5 | code: swingbot/core/scanning/requote.py::Requote, swingbot/core/scanning/scan_run.py::_stamp_persist_age, swingbot/core/scanning/scan_run.py::_trade_quote, swingbot/core/scanning/scan_run.py::_rebuild_stats, tests/scanning/test_scan_rebuild_wiring.py, tests/scanning/test_requote.py | spec: Switch list for step 2; Constraints | needs: V280-2, V280-8, V280-9b, V280-12, V280-17
V280-24 | part: 6 | code: swingbot/core/scanning/structure.py::analysis_cache_mode, swingbot/core/scanning/structure.py::cache_for_mode, swingbot/core/scanning/scan_run.py::_analysis_cache, swingbot/core/scanning/scan_run.py::_start_analysis_cache, tests/analysis_cache/test_structure_cache.py, tests/analysis_cache/test_analysis_cache_wiring.py, scripts/perf/analysis_cache_soak_report.py, docs/claude/known-traps.md | spec: Switch list for step 2; Constraints | needs: V280-2, V280-8, V280-13, V280-18
V280-25 | part: 6 | code: swingbot/admin/api_v1/conditional.py::_eligible, swingbot/admin/events/snapshot_listener.py::_start_on_first_request, swingbot/core/infra/store_snapshot.py::enabled, tests/admin_perf/conftest.py::snapshot_on, tests/admin_perf/test_snapshot_goldens.py, tests/test_config_v218_keys.py, docs/deploy/DEPLOY_HETZNER.md | spec: Switch list for step 2; Constraints | needs: V280-2, V280-14
V280-26 | part: 6 | code: swingbot/core/analytics/fingerprints.py::prebuilt_on, swingbot/core/analytics/prebuilt_views.py, swingbot/admin/api_v1/cancel_precision.py, swingbot/admin/api_v1/conditional.py::_prebuilt_eligible, swingbot/admin/api_v1/equity.py, swingbot/admin/api_v1/prebuilt_read.py, swingbot/refresher/snapshot_job.py, tests/admin_snapshots/test_prebuilt_switch.py | spec: Switch list for step 2; Constraints | needs: V280-2, V280-14, V280-25
V280-26b | part: 6 | code: docs/superpowers/plans/2026-12-21-v279-public-entry-and-read-only-demo_1-server-core.md, docs/superpowers/plans/2026-12-11-v272-security-hardening_1-config-roles.md | spec: Constraints | needs: V280-26
V280-27 | part: 6 | code: swingbot/core/marketdata/shared/admin_refresh.py::refresher_on, tests/admin/conftest.py::_pin_admin_refresher_off, scripts/dev/time_admin_routes.py, tests/refresher/test_loop.py, tests/admin_market/test_market_updates.py, tests/test_config_v201_keys.py, docker-compose.yml | spec: Switch list for step 2; Constraints | needs: V280-2, V280-14, V280-26
V280-28 | part: 7 | code: swingbot/core/scanning/analyze.py::attach_plan_v2, swingbot/core/scanning/plan_table.py, swingbot/core/scanning/alert_embeds.py::build_simple_alert, swingbot/core/scanning/qualify.py::_attach_plan, swingbot/core/scanning/scan_run.py::_issue_blocked, swingbot/core/scanning/scan_run.py::_attach_merged_plan, swingbot/core/scanning/scan_run.py::_alert_explanation, swingbot/core/scanning/scan_run.py::_live_plan, swingbot/core/scanning/short_run.py::_log_trade, swingbot/core/scanning/short_run.py::_alert_for, swingbot/core/scanning/outlook_run.py::_blocker, swingbot/core/infra/notifier.py::_clamped_stop_figures, swingbot/core/planning/rebuild.py::_rejection, tests/scanning/test_cutover.py | spec: Switch list for step 2; Non-goals and anti-goals; Constraints | needs: V280-9b, V280-10, V280-12, V280-16
V280-28b | part: 7 | code: tests/helpers.py, tests/scanning/test_engine_v2_plans.py, tests/scanning/test_embeds_v3.py | spec: Constraints | needs: V280-28
V280-29 | part: 7 | code: swingbot/scan_params.py::ScanParams, swingbot/core/backtesting/arms/reachability.py, swingbot/admin/guide/live_switches.py, docs/guide/07-trade-plan.md, scripts/reports/shadow_parity_report.py, tests/scripts/test_shadow_parity_report.py, tests/infra/test_config_flags.py, tests/admin/test_guide_switches.py, tests/test_config_fvg_mode.py, .env.example | spec: Switch list for step 2; Constraints | needs: V280-2, V280-28b
V280-30 | part: 7 | code: +tests/scanning/test_plan_engine_parity.py, +tests/scanning/test_no_plan_fallback.py, +tests/scanning/test_posting_parity.py, +tests/planning/test_parity_manager_session.py, +tests/commands/test_stream_tape_parity.py, +tests/marketdata/test_fetch_parity.py, +tests/admin_perf/test_production_mode_goldens.py, VERSION.json, scripts/dev/guide_sources.py, docs/deploy/DEPLOY_HETZNER.md | spec: Goals; Constraints | needs: V280-1, V280-2, V280-7
V280-31 | part: 8 | code: swingbot/commands/scanning/stream_monitor.py::_active, swingbot/core/marketdata/stream_watch.py::_enabled_from_config, tests/commands/test_stream_monitor.py, tests/marketdata/test_stream_watcher_conn.py, tests/test_config_v263_keys.py, docs/deploy/DEPLOY_HETZNER.md | spec: Switch list for step 2; Constraints | needs: V280-2, V280-7, V280-8, V280-12b
V280-32 | part: 8 | code: swingbot/core/scanning/scan_run.py::_early_reserve_cap, swingbot/config.py::warn_simple_first_without_early, swingbot/config.py::_apply_env, tests/scanning/test_early_post_scan.py, tests/test_config_v273_keys.py, tests/test_config_v259_keys.py, tests/test_config_v263_keys.py | spec: Switch list for step 2; Constraints | needs: V280-2, V280-7, V280-8, V280-12, V280-31
V280-33 | part: 8 | code: tests/conftest.py::_pin_dotenv_settings, pytest.ini, swingbot/core/scanning/fetch.py::_delta_chunk, swingbot/core/scanning/fetch.py::_crawl_aliased, swingbot/core/planning/plan_manager.py::_manager_daily, tests/scanning/test_crawl_delta_path.py, tests/scanning/test_frames_async.py, tests/planning/test_plan_manager_cached_frames.py | spec: Constraints | needs: V280-13
V280-33b | part: 8 | code: swingbot/core/scanning/fetch.py::_crawl_latest_data, swingbot/core/scanning/fetch.py::_crawl_delta, swingbot/core/planning/plan_manager.py::_manager_daily, swingbot/commands/scanning/loops.py::daily_reanchor, scripts/dev/record_scan_fixture.py, tests/scanning/test_crawl_delta_path.py, tests/planning/test_plan_manager_cached_frames.py | spec: Switch list for step 2; Constraints | needs: V280-2, V280-7, V280-8, V280-13, V280-33
V280-34 | part: 9 | code: tests/conftest.py::_pin_dotenv_settings, pytest.ini, swingbot/core/marketdata/shared/layer.py, swingbot/core/marketdata/shared/budget.py::take, swingbot/core/marketdata/shared/counters.py::count, swingbot/core/marketdata/shared/tape.py::demanded_symbols, swingbot/core/marketdata/yf_backoff.py, tests/admin/conftest.py::_pin_admin_refresher_off, tests/admin_snapshots/golden_book.py::golden_book, +tests/marketdata_passthrough.py | spec: Constraints | needs: V280-7, V280-27, V280-33
V280-34b | part: 9 | code: tests/conftest.py::_pin_dotenv_settings, tests/marketdata/test_provider_router.py, tests/marketdata/test_data_alpaca_routing.py, tests/commands/test_trade_monitor_task.py, tests/scanning/test_log_levels_v111.py | spec: Constraints | needs: V280-34
V280-35 | part: 9 | code: tests/admin/conftest.py::_pin_admin_refresher_off, tests/admin_market/conftest.py::market, tests/admin_perf/conftest.py::golden_seed, tests/admin_snapshots/golden_book.py::golden_book, swingbot/admin/market_values.py::read_quotes, swingbot/admin/freshness.py::page_daily | spec: Constraints | needs: V280-14, V280-27, V280-34b
V280-35b | part: 9 | code: tests/admin/conftest.py::_pin_admin_refresher_off, tests/admin/test_api_v1_trades.py::priced, tests/admin/test_api_v1_tape.py, tests/admin/test_watchlist_rows.py, tests/admin/test_api_v1_risk.py, tests/admin_snapshots/golden_book.py::golden_book | spec: Constraints | needs: V280-35
V280-36 | part: 10 | code: swingbot/core/market/events.py, swingbot/core/planning/plan_manager.py::monitor_quotes, swingbot/core/planning/plan_manager.py::_price_batch_fn, swingbot/core/planning/plan_manager.py::_legacy_price_batch, swingbot/core/scanning/execution_embeds.py, swingbot/commands/scanning/loops.py::_live_price_batch, swingbot/commands/scanning/loops.py::_legacy_live_price_batch, tests/market/test_events_shared_cache.py | spec: Switch list for step 2; Constraints | needs: V280-13, V280-35b
V280-37 | part: 10 | code: swingbot/core/marketdata/data_refresh.py, swingbot/core/marketdata/data_store.py, swingbot/core/marketdata/async_mode.py::effective_mode, swingbot/core/marketdata/yf_safe.py, swingbot/core/marketdata/yf_backoff.py, swingbot/core/marketdata/providers/router.py::_shared, swingbot/core/marketdata/shared/layer.py, swingbot/core/marketdata/shared/budget.py::take, swingbot/core/marketdata/shared/counters.py::count, swingbot/core/marketdata/shared/tape.py::record_demand | spec: Switch list for step 2; Constraints | needs: V280-34, V280-36
V280-37b | part: 10 | code: swingbot/core/marketdata/data.py::get_current_price_batch, swingbot/core/marketdata/data.py::_price_detail_layer | spec: Switch list for step 2; Constraints | needs: V280-37
V280-38 | part: 10 | code: swingbot/admin/api_v1/market.py::_tape_quotes, swingbot/admin/api_v1/market.py::_tape_quotes_direct, swingbot/admin/api_v1/market.py::_shared_tape_quotes, swingbot/admin/api_v1/market_updates.py, swingbot/admin/api_v1/money.py, swingbot/admin/api_v1/benchmark.py, swingbot/admin/tape_cache.py | spec: Switch list for step 2; Constraints | needs: V280-14, V280-22, V280-35b, V280-37b
V280-38b | part: 10 | code: swingbot/admin/api_v1/risk.py, swingbot/admin/api_v1/trades.py | spec: Switch list for step 2; Constraints | needs: V280-35b, V280-38
V280-39 | part: 10 | code: swingbot/admin/dashboard.py, swingbot/admin/queries.py::analytics_snapshot_read, swingbot/admin/watchlist_rows.py, swingbot/admin/freshness.py::layer_on | spec: Switch list for step 2; Constraints | needs: V280-27, V280-38b
V280-39b | part: 11 | code: swingbot/core/analytics/page_bodies.py, swingbot/core/analytics/risk_payload.py, swingbot/core/analytics/risk_read_model.py, swingbot/refresher/loop.py, swingbot/refresher/snapshot_job.py, swingbot/commands/scanning/ops_watch.py, swingbot/core/marketdata/shared/admin_refresh.py::refresher_on, swingbot/core/analytics/prebuilt_views.py::bars_kept, swingbot/core/marketdata/data.py::peek_cached_batch_price, swingbot/core/marketdata/data.py::warm_batch_price_cache_background, swingbot/core/marketdata/data.py::prefetch_prices, docker-compose.yml | spec: Switch list for step 2; Constraints | needs: V280-27, V280-39
V280-40 | part: 11 | code: .env.example, tests/test_config_v171_keys.py, tests/conftest.py::_pin_dotenv_settings, scripts/dev/time_admin_routes.py, docs/deploy/DEPLOY_HETZNER.md, docs/claude/known-traps.md, docs/claude/architecture.md | spec: Switch list for step 2; Constraints | needs: V280-2, V280-7, V280-8, V280-39b
V280-41 | part: 11 | code: VERSION.json, docs/deploy/DEPLOY_HETZNER.md | spec: Goals; Constraints; Follow-ups (not this spec) | needs: V280-1, V280-2, V280-7
```
