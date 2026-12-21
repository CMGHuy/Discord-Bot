# v280 — Feature-switch cleanup: dead settings and finished-migration rollback switches

**Version:** ui 1.63.0 · bot 2.26.0
**Bump:** bot patch — production behaves exactly as today; the Settings page loses entries that did nothing or only selected a retired code path
**Edge:** none (integrity) — nothing scanned, alerted, sized or traded changes in production
**Screen:** exempt (integrity)
**Panel:** staff-engineer, quant-engineer, risk-manager
**Status:** written 2026-12-21 on Opus from a production audit the same day; the partner chose scope (groups 1+2), the throttle outcome and approach A in that session.

## Why

On 2026-12-21 the partner asked which production features are off or unused, and whether they should go.
A read-only audit compared every non-sensitive setting the live bot has loaded (93 entries, `config.FIELDS`)
with the code that reads it, 12 days of logs and the Postgres tables. It found three groups:

1. **Settings that do nothing or mislead.** Most serious: `DD_THROTTLE_ENABLED=off` in production, yet the
   drawdown throttle cuts size and can pause new entries, because `core/edge/throttle.current_throttle` and
   its callers (`core/edge/portfolio_state.py:186`, `core/backtesting/backtest_wf.py:461`) never read it.
   The only reader is the admin guide (`admin/guide/live_rules.py:76`), which shows the false "off" to the
   partner. Also, `EXTENDED_HOURS_EXIT_CHECK` is read by nothing. `SCALE_OUT_ENABLED` is copied into
   `ScanParams.scale_out_enabled` (`scan_params.py:142`), and nothing reads that field after that. Engines
   always scale out (`arms/reachability.py:146`). `TURTLE_SOUP_`, `SHORT_UNIVERSE_` and
   `COMPRESSION_SHORT_RESEARCH_MODE` sit among the live settings, but by their own help text only replay
   reads them.
2. **Rollback switches for finished migrations.** Each one keeps a retired code path alive beside the live
   one. Ten defaults also disagree with production, so a fresh install or a lost `.env` line silently brings
   the old path back.
3. **Off features with code behind them** (email/push, digest, decision chart, pyramiding, pre-registered
   vetoes and exits, …). **Out of scope here**: each needs its ledger verdict first, in a later spec.

This spec covers groups 1 and 2. What it buys: the Settings page and admin guide stop lying, fewer
parallel paths for every future change to reason about, and fresh installs that match production.

## Decisions (partner, 2026-12-21)

- **Scope:** groups 1 and 2 only. Group 3 comes later, after a ledger check.
- **Drawdown throttle:** it stays always on, exactly as production runs it today. Delete
  `DD_THROTTLE_ENABLED` and correct the admin guide. Do not wire the switch in.
- **Approach A, two steps:** (1) every default becomes what production runs today; (2) delete a switch and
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
  replay reachability tables. The admin guide states that the drawdown throttle is always on, with its
  ladder.
- G2. The three `*_RESEARCH_MODE` keys leave the live Settings page. They move to wherever replay-only
  knobs belong (the builder chooses: a replay section in `FIELDS` that the Settings page hides, or the replay
  parameter object). The replay scripts still read them.
- G3. Every `FIELDS` default equals the value production runs on 2026-12-21. Known mismatches:
  `DAILY_DELTA_FETCH`, `MARKETDATA_LAYER`, `PLAN_REBUILD_ENABLED`, `TAPE_SHARED_ENABLED`, `STREAM_MONITOR`,
  `ALERT_EARLY_POST`, `ALERT_SIMPLE_FIRST`, `ANALYSIS_CACHE` and `MARKETDATA_ASYNC` → on;
  `AVWAP_LEVELS_ENABLED` → off. The builder re-reads production (read-only, via `prod-inspector`) before
  this task, because values may have moved since.
- G4. The switches below are removed with their retired branches. The live branch becomes unconditional.
  Tests that exercised only the retired branch are deleted, and tests that covered both keep the live half.
- G5. Production behaves byte-identically. The same scan on the same data gives the same plans, sizes and
  alerts before and after each removal (see Constraints).

## Switch list for step 2

Eligibility rule: the feature's plan has been in `implemented/` for **at least 14 days when the removal
task runs**, and production has run the live value continuously since (no rollback in `DEPLOY_HETZNER.md`
or the `.env` history). This is Claude's call: 14 days covers two weekly cron cycles and two option
expiries. A switch that fails the rule keeps its corrected default and is listed in the plan's `## Handoff`
for a later pass.

| Switch | Retired path | Closed out | Eligible on 2026-12-21 |
|---|---|---|---|
| `PLAN_ENGINE_V2` (off, shadow) | legacy plan builder and shadow comparison, about 22 read sites | long ago | yes |
| `INTRADAY_MANAGER_V2` | no 60 s manager | long ago | yes |
| `INTRADAY_RTH_ONLY` | pre-v64 always-on manager | v64, 2026-08-30 | yes |
| `ALPACA_ENABLED` | yfinance live bars | v106, 2026-10-16 | yes |
| `TRAINING_DATA_SOURCE=yfinance` | yfinance history | v162, 2026-10-16 | yes |
| `MARKETDATA_LAYER`, `DAILY_DELTA_FETCH`, `PLAN_REBUILD_ENABLED`, `TAPE_SHARED_ENABLED` | per-process fetch | v171, 2026-11-04 | yes |
| `ADMIN_REFRESHER` | pre-v201 admin reads | v201, 2026-11-04 | yes |
| `ADMIN_STORE_SNAPSHOT` | pre-v218 store reads | v218, 2026-11-11 | yes |
| `ADMIN_PREBUILT_VIEWS` | pre-v250 per-request analytics | v250, 2026-12-05 | yes |
| `ANALYSIS_CACHE` | uncached analysis | v245, 2026-12-08 | from 2026-12-22 |
| `SESSION_MODEL=rth`, `RTH_BAR_SOURCE` rebuild | pre-v266 session table | v266, 2026-12-13 | from 2026-12-27 |
| `STALE_FRAME_GUARD`, `FRESHNESS_BY_DATE` | pre-v271 freshness | v271, 2026-12-15 | from 2026-12-29 |
| `STREAM_MONITOR`, `ALERT_EARLY_POST` | no stream, batch posting | v263, 2026-12-17 | from 2026-12-31 |
| `EXT_ENTRIES` | RTH-only entries | v267, 2026-12-20 | from 2027-01-03 |
| `MARKETDATA_ASYNC`, `ALERT_SIMPLE_FIRST` | sync fetch, chart-first | v262 and v273 still live | no: defaults only |

A switch whose value is a mode selector with a value still in use (for example `SESSION_MODEL`,
`RTH_BAR_SOURCE`) loses only its retired value. The builder decides whether the setting then still has a
reason to exist.

## Non-goals and anti-goals

- No group 3 feature is touched. No off feature's code is deleted here, even if it looks abandoned.
- The throttle ladder, the streak multiplier and the sizing maths do not change.
- **Anti-goal:** any change in what production scans, alerts, sizes or posts. A removal that changes one
  byte of a plan is a failed task, not an acceptable side effect.
- No new switches. Group 3 measurement switches stay as they are.

## Constraints

- **Parity proof per removal.** Before a removal commit lands, a fixed replay (a recorded scan day, the
  same tickers and the same data) gives identical plan tables and position sizes on the old flag value and
  on the new hard-wired code. The builder picks the replay harness that already exists for this. This is
  what `quant-engineer` checks.
- **Production `.env`.** Removed keys stay harmless if they are still present (`config.reload` ignores
  unknown keys; the builder verifies this). Deleting them from the VM `.env` is a production change: it goes
  through `mirror-prod`, together with `DEPLOY_HETZNER.md`, at deploy.
- Complexity gate: removing a branch may only lower a function's complexity. Behaviour-preserving
  refactors only (`code-complexity.md`).
- Skills, agents and guide chapters that cite a removed switch (`known-traps.md`, `alert-surface`,
  `admin/guide/live_switches.py`, the reachability tables) are aligned in the same work
  (`document-lifecycle.md`).
- Tests: retired-branch tests are deleted, not skipped. New tests pin each corrected default against a
  production snapshot fixture, and pin the throttle running with no setting at all.

## Left to the builder

- Where replay-only knobs live after G2.
- Task order inside step 2. Suggested: `PLAN_ENGINE_V2` last, because it is the largest.
- Whether a mode setting left with one value is deleted or kept for display.

## Follow-ups (not this spec)

- Group 3: check each off feature against `preregistration-ledger.jsonl`. Delete the code behind CLOSED
  NO-LIFT results, and keep measurements that are still open.
- Slash-command usage is not logged at all (the audit found only "Synced N slash command(s)" lines), so
  which commands are unused cannot be measured. A small events addition would make it measurable.
- Separate from this spec: the weekly `history_store` check failed on 2026-12-20 with 1149 unexplained gaps.
