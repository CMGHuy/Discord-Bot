# v280 — Feature-switch cleanup: dead settings and finished-migration rollback switches

**Version:** ui 1.63.0 · bot 2.26.0
**Bump:** bot patch — production behaves exactly as today; the Settings page loses entries that did nothing or only selected a retired code path
**Edge:** none (integrity) — nothing scanned, alerted, sized or traded changes in production
**Screen:** exempt (integrity)
**Panel:** staff-engineer, quant-engineer, risk-manager
**Status:** written 2026-12-21 on Opus from a production audit the same day; revised 2026-12-23 after the panel (three partner decisions, § Decisions). The plan follows.

## Why

On 2026-12-21 the partner asked which production features are off or unused, and whether they should go.
A read-only audit compared every non-sensitive setting the live bot has loaded (93 entries, `config.FIELDS`)
with the code that reads it, 12 days of logs and the Postgres tables. It found three groups:

1. **Settings that do nothing or mislead.** `DD_THROTTLE_ENABLED` gates nothing. **Corrected 2026-12-23:**
   the first version said the drawdown throttle cuts live size regardless of the switch. It does not.
   `account._edge_risk_pct` calls `effective_risk_pct` without `throttle_mult`, so live sizes never see it;
   `current_throttle` feeds only the Risk page, the growth command, the account-reset output and the
   walk-forward backtest. The guide (`docs/guide/08-sizing-risk.md`) already says so. `EXTENDED_HOURS_EXIT_CHECK`
   is read by nothing. `SCALE_OUT_ENABLED` is copied into `ScanParams.scale_out_enabled`
   (`scan_params.py`), and nothing reads that field after that; engines always scale out
   (`arms/reachability.py`). `TURTLE_SOUP_`, `SHORT_UNIVERSE_` and `COMPRESSION_SHORT_RESEARCH_MODE` sit
   among the live settings, but by their own help text only replay reads them.
2. **Rollback switches for finished migrations.** Each one keeps a retired code path alive beside the live
   one. Ten defaults also disagreed with production on 2026-12-21, so a fresh install or a lost `.env` line silently brings
   the old path back.
3. **Off features with code behind them** (email/push, digest, decision chart, pyramiding, pre-registered
   vetoes and exits, …). **Out of scope here**: each needs its ledger verdict first, in a later spec.

This spec covers groups 1 and 2. What it buys: the Settings page and admin guide stop lying, fewer
parallel paths for every future change to reason about, and fresh installs that match production.

## Decisions (partner, 2026-12-21)

- **Scope:** groups 1 and 2 only. Group 3 comes later, after a ledger check.
- **Drawdown throttle (re-decided 2026-12-23 on the corrected facts):** delete only the dead
  `DD_THROTTLE_ENABLED` key. Live sizes do not change. The guide keeps saying that the live scan does not
  apply the ladder, minus the mention of the setting.
- **AVWAP (2026-12-23):** `AVWAP_LEVELS_ENABLED` is out of this spec. Its default stays on, as the v35
  pre-registration shipped it; production stays off; the mismatch is a recorded exception (§ Follow-ups).
- **Emergency switches (2026-12-23):** `SESSION_MODEL`, `RTH_BAR_SOURCE`, `EXT_ENTRIES`,
  `STALE_FRAME_GUARD` and `FRESHNESS_BY_DATE` stay, with every value they have today. They are operating
  controls, not migration leftovers, and `EXT_ENTRIES` is what the open 23h comparison turns off.
- **Approach A, two steps:** (1) the defaults named in G3 become what production runs today; (2) delete a switch and
  its retired path only when the feature's plan is closed out in `plans/implemented/`. A switch still
  inside its settling window keeps the switch, with the corrected default.

## Approaches considered

- **A (chosen): two steps.** Step 1 fixes the defaults with no production change. Step 2 removes switches
  only for closed-out work, one commit per switch, so each removal can be reverted on its own.
- **B: remove every switch at once,** including features shipped only days ago. It deletes the most code but
  leaves no off switch for a feature that has not settled. Rejected.
- **C: defaults only.** It fixes the defaults and keeps every switch and path. It deletes almost nothing,
  and the parallel paths stay. Rejected.

## Goals

- G1. `DD_THROTTLE_ENABLED`, `EXTENDED_HOURS_EXIT_CHECK` and `SCALE_OUT_ENABLED` (with the dead
  `ScanParams.scale_out_enabled` field) are gone from `FIELDS`, `.env.example`, the admin guide and the
  replay reachability tables. The guide's throttle text stays true and no longer cites the setting.
- G2. The three `*_RESEARCH_MODE` keys leave the live Settings page. They **stay in `config.FIELDS`** with
  the same names and search class and are only hidden from that page: `measure_arms.py --knob`,
  `apply_knobs`, `ScanParams` and the reachability registry all need the `FIELDS` entry.
- G3. These eight `FIELDS` defaults, and no others, become `on`/`true`, the value production runs:
  `DAILY_DELTA_FETCH`, `MARKETDATA_LAYER`, `PLAN_REBUILD_ENABLED`, `TAPE_SHARED_ENABLED`, `STREAM_MONITOR`,
  `ALERT_EARLY_POST`, `ANALYSIS_CACHE` and `MARKETDATA_ASYNC`. `ALERT_SIMPLE_FIRST` was dropped on
  2026-12-23: production turned it off after V273-17 failed (`5d9e1c6e4`). The builder re-reads
  production first (read-only, via `prod-inspector`); a key whose value has moved is left alone and goes to
  the partner. No other mismatch is copied: a temporary risk-off value must never become a default.
- G4. The switches below are removed with their retired branches. The live branch becomes unconditional.
  Tests that exercised only the retired branch are deleted, and tests that covered both keep the live half.
- G5. Production behaves byte-identically. The same scan on the same data gives the same plans, sizes and
  alerts before and after each removal (see Constraints).

## Switch list for step 2

Eligibility rule: the feature's plan has been in `implemented/` for **at least 14 days when the removal
task runs**, and production has run the live value continuously since (no rollback in `DEPLOY_HETZNER.md`
or the `.env` history). A change to the code the switch guards restarts the 14 days. This is Claude's call:
14 days covers two weekly cron cycles and two option expiries. A switch that fails the rule keeps its corrected default and is listed in the plan's `## Handoff`
for a later pass.

| Switch | Retired path | Closed out | Eligible on 2026-12-21 |
|---|---|---|---|
| `PLAN_ENGINE_V2` (off, shadow) | legacy plan builder and shadow comparison, about 22 read sites | long ago | yes |
| `INTRADAY_MANAGER_V2` | no 60 s manager | long ago | yes |
| `INTRADAY_RTH_ONLY` | pre-v64 always-on manager | v64, 2026-08-30 | yes |
| `ALPACA_ENABLED` | only the flag check: yfinance stays for ineligible symbols, missing keys and an open breaker | v106, 2026-10-16 | yes |
| `PLAN_REBUILD_ENABLED`, `TAPE_SHARED_ENABLED` | per-process rebuild and tape | v171, 2026-11-04 | yes |
| `MARKETDATA_LAYER`, `DAILY_DELTA_FETCH` | per-process fetch | v171, 2026-11-04 | after V262-26b, which rewrites the same `fetch.py` branches |
| `ADMIN_REFRESHER` | pre-v201 admin reads | v201, 2026-11-04 | yes |
| `ADMIN_STORE_SNAPSHOT` | pre-v218 store reads | v218, 2026-11-11 | yes |
| `ADMIN_PREBUILT_VIEWS` | pre-v250 per-request analytics | v250, 2026-12-05 | yes |
| `ANALYSIS_CACHE` | uncached analysis | v245, 2026-12-08 | from 2026-12-22 |
| `STREAM_MONITOR` | no stream | v263, 2026-12-17 | from 2026-12-31 |
| `ALERT_EARLY_POST` | only the flag check: the admin scan, `!check`, `/scan` and the recap keep end-of-scan posting | v263, 2026-12-17 | from 2026-12-31; its coupling to `ALERT_SIMPLE_FIRST` in `config.py` changes in the same commit |
| `MARKETDATA_ASYNC` | sync fetch | v262 still live | no: default only |
| `ALERT_SIMPLE_FIRST` | chart-first | v273 still live, off in production | no: untouched |

**Not in the table on purpose:** the five emergency switches (§ Decisions), and `TRAINING_DATA_SOURCE`,
which is a live selector: the Tuning page offers both sources, live badges are pinned to yfinance registry
rows, and `BACKTEST_CACHE_DIR` forces yfinance.

**`PLAN_ENGINE_V2` keeps its failure path.** With the engine on, an exception while building a v2 plan
leaves `plan_v2=None`. When the item is then rebuilt at a confirmed price, `rebuild._rejection` drops it if
the plan still cannot be built. When the price is unconfirmed or the item is not rebuilt, the alert still
posts with the scenario's own numbers and without the issue-time heat gate. That is today's behaviour, so
G5 keeps both halves: the display fallback for `plan is None` stays and a test pins each half. Whether such an alert should be dropped is a risk decision of its own (§ Follow-ups).

## Non-goals and anti-goals

- No group 3 feature is touched. No off feature's code is deleted here, even if it looks abandoned.
- The throttle ladder, the streak multiplier and the sizing maths do not change.
- **Anti-goal:** any change in what production scans, alerts, sizes or posts. A removal that changes one
  byte of a plan is a failed task, not an acceptable side effect.
- No new switches. Group 3 measurement switches stay as they are.

## Constraints

- **Parity proof per removal, named per family.** "Before" is the value production runs, never the old code
  default, and both sides run with `.env` overrides controlled. No existing harness replays a recorded scan
  day through to live plans and sizes (`scan_replay` sits below fetch and posting and carries no size), so:
  - *Plan engine:* a new fake scan through `analyze` and `scan_run` that compares plan fields, sizes and
    posted embeds, LONG and SHORT. It is its own task, built before any removal.
  - *Fetch* (`ALPACA_ENABLED`, `MARKETDATA_LAYER`, `DAILY_DELTA_FETCH`, `ANALYSIS_CACHE`): equal frames and
    provider calls from recorded provider responses.
  - *Manager, stream and posting* (`INTRADAY_*`, `STREAM_MONITOR`, `ALERT_EARLY_POST`,
    `PLAN_REBUILD_ENABLED`, `TAPE_SHARED_ENABLED`): equal events and posts from one scripted session.
  - *Admin* (`ADMIN_*`): route goldens, extending `tests/admin_perf/test_snapshot_goldens.py`.
- **Test seams first.** `tests/conftest.py` pins `MARKETDATA_LAYER` off for every test, and that key and
  `PLAN_ENGINE_V2` appear in 68 and 54 test files. A removal whose old value the suite relies on gets its
  replacement seam as a separate, earlier task.
- **Production `.env`.** `config.reload` ignores unknown keys, so removed keys are harmless there. They
  **stay in the VM `.env` until no pre-v280 image is a rollback target**: `rollback_code.sh` does not touch
  `.env`, and an older image without the keys would start on its old defaults. `DEPLOY_HETZNER.md` gets that
  rule and the later clean-up step; the clean-up goes through `mirror-prod`.
- **Runbooks.** Each removed switch that a runbook names as a rollback (`ADMIN_STORE_SNAPSHOT`,
  `ADMIN_REFRESHER`, `ANALYSIS_CACHE`, …) has that text changed to the image rollback in the same commit.
- **Order against open work.** v272 and v279 insert settings next to `ADMIN_PREBUILT_VIEWS`: its removal
  re-anchors whichever of them is not merged yet. v281 lands first (it edits `plan_store` and `fetch.py`).
- Complexity gate: removing a branch may only lower a function's complexity. Behaviour-preserving
  refactors only (`code-complexity.md`).
- Skills, agents and guide chapters that cite a removed switch (`known-traps.md`, `alert-surface`,
  `admin/guide/live_switches.py`, the reachability tables) are aligned in the same work
  (`document-lifecycle.md`).
- Tests: retired-branch tests are deleted, not skipped. New tests pin the eight corrected defaults,
  and pin that live sizing takes no throttle multiplier.

## Left to the builder

- Task order inside step 2. Suggested: `PLAN_ENGINE_V2` last, because it is the largest.

## Follow-ups (not this spec)

- Group 3: check each off feature against `preregistration-ledger.jsonl`. Delete the code behind CLOSED
  NO-LIFT results, and keep measurements that are still open.
- Slash-command usage is not logged at all (the audit found only "Synced N slash command(s)" lines), so
  which commands are unused cannot be measured. A small events addition would make it measurable.
- Separate from this spec: the weekly `history_store` check failed on 2026-12-20 with 1149 unexplained gaps.
- `AVWAP_LEVELS_ENABLED`: on in code and backtests, off in production. Closing the gap either way needs its
  own change (backtest comparability, or a change to live alerts).
- An alert whose v2 plan failed to build, and whose price is unconfirmed or was not rebuilt, posts with
  legacy numbers and skips the heat gate. Decide whether to drop it.

## Panel review

Reviewed 2026-12-23 at `3d8b6efe1`.

- staff-engineer: BLOCKING, the throttle never reaches live sizing -- applied: premise corrected, partner re-decided.
- staff-engineer: BLOCKING, deleting `.env` keys breaks the code-only rollback -- applied: keys stay until no old image is a target.
- staff-engineer: BLOCKING, several switches are documented kill switches -- applied: five kept (partner), other runbooks rewritten.
- staff-engineer: `ALPACA_ENABLED` and `TRAINING_DATA_SOURCE` paths are live -- applied: flag check only; the selector left the table.
- staff-engineer: end-of-scan posting is not retired -- applied.
- staff-engineer: 2.26.1 changed guarded code -- applied: the 14 days restart; both affected switches are kept anyway.
- staff-engineer: test cost unstated -- applied: seams are their own tasks.
- staff-engineer, quant-engineer: BLOCKING, the AVWAP default moves replay and reverses v35 -- applied: out of scope (partner).
- staff-engineer, quant-engineer: BLOCKING, no harness proves live parity -- applied: a proof named per family.
- staff-engineer: overlap with v262 and v273 -- applied: `MARKETDATA_LAYER` and `DAILY_DELTA_FETCH` wait for V262-26b.
- staff-engineer: v272 and v279 anchors -- applied: re-anchoring rule.
- quant-engineer: BLOCKING, deleting `TRAINING_DATA_SOURCE` falls back to yfinance in two readers -- applied: the setting stays.
- quant-engineer: BLOCKING, yfinance history is not retired -- applied: same.
- quant-engineer: BLOCKING, research knobs must stay in `FIELDS` -- applied: G2 fixed.
- quant-engineer: compare against production's value, not the old default -- applied.
- risk-manager: BLOCKING, a failed v2 build posts legacy numbers -- applied: kept and pinned, follow-up recorded.
- risk-manager: `EXT_ENTRIES` is the lever of an open comparison -- applied: kept.
- risk-manager: "every default equals production" could ship a temporary value -- applied: only named keys.
