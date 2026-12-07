# v267 — 23h plan lifecycle, part 10: docs, Codex mirror and release

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-04-v267-23h-plan-lifecycle-design.md](../specs/2026-12-04-v267-23h-plan-lifecycle-design.md)
**Index:** [2026-12-04-v267-23h-plan-lifecycle_0-index.md](2026-12-04-v267-23h-plan-lifecycle_0-index.md) — Global Constraints, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Part 10 runs after every code task (V267-1..V267-31) is merged on the
worktree branch. It writes down what the plan changed so the next agent does
not rediscover it (known traps, architecture, skills, the Codex mirror, the
deploy runbook, the guide chapters whose `sources:` the plan touched), then
releases: version bump, the OPEN pre-registration row for the one-shot
23h-vs-RTH comparison, and the spec's `## Results` entry. No task here runs the
full suite; CI runs it after the push and the releasing session watches it
to green.

**What V267-2 already did and this part only checks:** the four config keys
(`EXT_ENTRIES`, `EXT_PRINT_BAND_R`, `EXT_QUOTE_MAX_AGE_S`, `EXT_LOSS_STREAK`)
are `swingbot/config.py` Fields in section "Plan Engine v2" and are listed in
`.env.example` after `TRAIL_NOTIFY_MIN_R`. V267-32 asserts that with a script
and V267-32b documents them for the operator in `docs/deploy/DEPLOY_HETZNER.md`;
neither re-adds them.

**Split:** V267-32 → V267-32b (the guide chapters), because the docs, skills
and runbook text plus the guide edits would pass 20 KB in one task.

# Phase 10: Docs and release


### Task V267-32: Docs, traps and Codex mirror

**Model:** haiku — documentation and skill text from a fixed script; every name it writes is already in the code, checked by `git grep` before the edit.

**Files:**
- Modify: `docs/claude/known-traps.md` (new last section `## 23h plan lifecycle (v267): resting orders, print filter, brake`; one pointer paragraph at the end of `## The full state machine now runs across the whole Berlin-local active window`)
- Modify: `docs/claude/architecture.md` (§ Plan engine, registry and scan pipeline: one bullet after the `**Market-on-open path (v192, off by default).**` bullet)
- Modify: `AGENTS.md` (the `architecture.md` and `known-traps.md` bullets under "Read the `docs/claude/` file", ~:195-197)
- Modify: `.claude/skills/alert-surface/SKILL.md`, `.claude/skills/prod-incident/SKILL.md` (~:69), `.claude/skills/risk-manager/SKILL.md` (~:34)
- Regenerate: `.agents/skills/alert-surface/SKILL.md`, `.agents/skills/prod-incident/SKILL.md`, `.agents/skills/risk-manager/SKILL.md` (`python scripts/dev/sync_codex.py`)
- Not here: `docs/deploy/DEPLOY_HETZNER.md` and the guide chapters are V267-32b (split for size).

**Interfaces:**
- Consumes (documents only, every one from an earlier task): `plan_manager.ext_phase`, `plan_manager.resting_model`, `plan_manager.live_print`, `plan_manager.bucket_day`, `plan_manager.overnight_feed_status` (V267-8, V267-9, V267-11); `ext_prints.band`, `ext_prints.confirm_step`, `ext_prints.stop_fill_price`, `ext_prints.limit_fill_price` (V267-6, V267-7); `fills.half_tick`, `fills.limit_through` (V267-5); `router.minute_bars_since`, `router.MINUTE_BARS_MAX_LAG` (V267-1); `ext_feed.ExtFeedMixin` (V267-11); `net_r.net_r_total`, `net_r.planned_risk` (V267-15); `session_expiry.trade_date_end` (V267-14); `ext_brake.BRAKE_KEY`, `ext_brake.record_exit`, `ext_brake.ext_entries_effective` (V267-4); `issue_gate.issue_rejection`, `issue_gate.stamp_issue` (V267-17); `order_line.order_lines`, `order_line.order_line_doc` (V267-22); `lifecycle_embeds.session_print_line` (V267-23); `rth_counterfactual.run_pending`, `PlanRthCfRepository.write_once`, `rth_pairs.decisive`, `scripts/reports/rth_cf_verdict.py` (V267-3, V267-24, V267-26, V267-26b); config `EXT_ENTRIES`, `EXT_PRINT_BAND_R`, `EXT_QUOTE_MAX_AGE_S`, `EXT_LOSS_STREAK` (V267-2).
- Produces: the doc heading `23h plan lifecycle (v267)` that `alert-surface` reads through `doc_section.py`. No code.

- [ ] **Step 1: Write the failing check**

Run from the worktree root. It fails now (no v267 text anywhere) and is the task's acceptance check:

```bash
python - <<'EOF'
import pathlib, sys
from swingbot import config

need = {
    "docs/claude/known-traps.md": [
        "## 23h plan lifecycle (v267): resting orders, print filter, brake",
        "plan_manager.ext_phase", "plan_manager.resting_model", "fills.limit_through",
        "plan rejected (portfolio heat)", "ext_brake.ext_entries_effective",
        "PlanRthCfRepository.write_once", "Since v267, under `SESSION_MODEL=23x5`"],
    "docs/claude/architecture.md": ["**23h plan lifecycle (v267).**", "planning/ext_feed.py",
                                    "edge/issue_gate.py", "analytics/rth_pairs.py"],
    "AGENTS.md": ["v267 23h plan lifecycle"],
    ".claude/skills/alert-surface/SKILL.md": ['"23h plan lifecycle"', "order_line.py",
                                              "session_print_line"],
    ".claude/skills/prod-incident/SKILL.md": ["`portfolio heat`", "`ext_brake`"],
    ".claude/skills/risk-manager/SKILL.md": ["swingbot/core/edge/issue_gate.py",
                                             "swingbot/core/edge/ext_brake.py"],
    ".env.example": ["EXT_ENTRIES=", "EXT_PRINT_BAND_R=", "EXT_QUOTE_MAX_AGE_S=",
                     "EXT_LOSS_STREAK="],
}
missing = [f"{p}: {s}" for p, subs in need.items()
           for s in subs if s not in pathlib.Path(p).read_text(encoding="utf-8")]
missing += [f"config.{k}" for k in ("EXT_ENTRIES", "EXT_PRINT_BAND_R",
                                    "EXT_QUOTE_MAX_AGE_S", "EXT_LOSS_STREAK")
            if not hasattr(config, k)]
print("\n".join(missing) or "OK")
sys.exit(1 if missing else 0)
EOF
```

- [ ] **Step 2: Run it to verify it fails**

Expected: exit 1, listing every doc string (the `.env.example` and `config.*` lines must NOT be listed: V267-2 added them; if they are, stop and report, V267-2 is not merged).

- [ ] **Step 3: Verify every name the docs will cite exists**

```bash
git grep -n -e "def ext_phase" -e "def resting_model" -e "def live_print" -e "def bucket_day" -e "def overnight_feed_status" -- swingbot/core/planning/plan_manager.py
git grep -n -e "def band" -e "def confirm_step" -e "def stop_fill_price" -e "def limit_fill_price" -- swingbot/core/planning/ext_prints.py
git grep -n -e "def half_tick" -e "def limit_through" -- swingbot/core/backtesting/instrument/fills.py
git grep -n -e "def minute_bars_since" -e "MINUTE_BARS_MAX_LAG =" -- swingbot/core/marketdata/providers/router.py
git grep -n -e "class ExtFeedMixin" -- swingbot/core/planning/ext_feed.py
git grep -n -e "def net_r_total" -e "def planned_risk" -- swingbot/core/planning/net_r.py
git grep -n -e "def trade_date_end" -- swingbot/core/planning/session_expiry.py
git grep -n -e "BRAKE_KEY =" -e "def record_exit" -e "def ext_entries_effective" -- swingbot/core/edge/ext_brake.py
git grep -n -e "def issue_rejection" -e "def stamp_issue" -- swingbot/core/edge/issue_gate.py
git grep -n -e "def order_lines" -e "def order_line_doc" -- swingbot/core/presentation/order_line.py
git grep -n -e "def session_print_line" -- swingbot/core/scanning/lifecycle_embeds.py
git grep -n -e "def run_pending" -- swingbot/core/analytics/rth_counterfactual.py
git grep -n -e "def write_once" -- swingbot/core/db/repositories/plan_rth_cf.py
git grep -n -e "def decisive" -- swingbot/core/analytics/rth_pairs.py
git grep -n -e "def rth_cf_step" -- swingbot/refresher/rth_cf.py
git grep -n -e "ext-brake" -- swingbot/admin/api_v1/risk.py
ls scripts/reports/rth_cf_verdict.py scripts/ops/overnight_feed_check.py
```

Expected: every line hits. A miss means that task's name drifted: use the real name in the text below and note it in the commit message; never cite a name that does not exist.

- [ ] **Step 4: `docs/claude/known-traps.md` — append the section at the end of the file**

```markdown
## 23h plan lifecycle (v267): resting orders, print filter, brake

Under `SESSION_MODEL=23x5` (v266) the PlanManager steps plans in every live
phase and, outside `regular`, books the orders the broker rests. Under `rth`
every path is byte-identical to before v267, pinned per migrated caller.

- **Two predicates, nowhere else.** `plan_manager.ext_phase(now)` (23x5 and a
  live phase other than `regular`) and `plan_manager.resting_model(plan)`
  (23x5 and `plan.ext_eligible is True`). Outside regular the stop of every
  ACTIVE/PARTIAL plan is evaluated; entry limits and targets only for
  resting-model plans. `ext_eligible` is stamped once at issue
  (`issue_gate.stamp_issue`) and never rewritten; `None` (plans issued before
  v267) behaves as `EXT_ENTRIES=off`. A leg rule that reads the phase itself
  instead of these two is the bug.
- **Not resting.** Stop-entry plans and v192 waiting-market plans keep their
  RTH-only entry stage; outlook (`next_session_scan`) stop entries are the one
  exception and rest from issue. Turtle Soup is built PENDING with
  `waits_next_open=True` and fills at the 09:30 auction.
- **Print filter.** A print counts only inside `[bid, ask]` widened by
  `ext_prints.band(price, r_dollars)` (`EXT_PRINT_BAND_R`, never under a tick),
  with a quote no older than `EXT_QUOTE_MAX_AGE_S`. A crossed, zero-width or
  missing quote falls to `PREMARKET_STOP_CONFIRM_POLLS` consecutive polls
  beyond the level (`ext_prints.confirm_step`; counts in memory, so a restart
  resets them). Every level comparison uses half a tick (`fills.half_tick`);
  the strict limit rule is `fills.limit_through`, shared with the replay. A
  second copy of either is the bug.
- **Minute bars or `sampled`.** `router.minute_bars_since` returns None unless
  Alpaca is the active provider and its newest bar is within
  `router.MINUTE_BARS_MAX_LAG` (120 s). None books the leg `sampled` from the
  poll price, never as a bar fill on stale data; the free SIP feed lags 15 min
  and always reads as None. `plan_manager.overnight_feed_status()` (the admin
  status block's `overnight_feed`) says which applies.
- **Untimed prints are never live.** `plan_manager.live_print(now, trade_at)`:
  a print with no timestamp, or from before the current phase began, is
  neither continuous nor a fill (yfinance `prepost=True` returns yesterday's
  after-hours close at 02:00 ET). `_last_seen` and every day stamp key on
  `plan_manager.bucket_day` (v266 `trade_date`), so a Friday print never makes
  Sunday 21:00 continuous, and a restart makes the next crossing a gap.
- **Fill prices** come from `ext_prints.stop_fill_price` /
  `ext_prints.limit_fill_price` through `PlanManager._stop_fill` /
  `_target_fill`; one minute bar touching stop and target books the stop. The
  booking print is stored (`fill_print`, `exit_print`, event
  `detail["print"]`) and shown by `lifecycle_embeds.session_print_line`.
- **R is booked once.** `net_r.net_r_total(plan, days=...)` sums all legs net
  of frictions through `frictions.net_r_legs` (the measured half-spread
  replaces model slippage on quoted legs) over `net_r.planned_risk(plan)`.
  `record_plan_fill` keeps the issue-time `shares`. Per-leg `r` values stay as
  booked before v267.
- **Heat rejects at issue.** `issue_gate.issue_rejection` runs before the plan
  is persisted on every issue path (`scan_run`, `short_run`, `outlook_run`,
  `strategy_pass`): open trades plus every PENDING plan without a trade row at
  `risk_pct`, a placeholder trade counted once. A breach logs
  `plan rejected (portfolio heat)` or `plan rejected (correlated heat)`; nothing
  is stored or posted. A quiet day is now the 2% cap **or** heat: grep both.
  The flag-only `heat_blocked` / `cluster_blocked` stamps remain for a race.
- **The brake is a DB row, never `.env`.** `ext_brake.BRAKE_KEY`
  (`"ext_brake"`) is a second `killswitch` row. `EXT_LOSS_STREAK` consecutive
  outside-regular stop-outs set it (`ext_brake.record_exit`);
  `ext_brake.ext_entries_effective()` is `EXT_ENTRIES == "on"` and brake off,
  and False when the read fails. Only the admin Risk page clears it
  (`POST /api/v1/risk/ext-brake` with `{"on": false}`). Flips reach only plans
  issued afterwards.
- **Expiry.** One-session plans end at `session_expiry.trade_date_end(D)`:
  20:00 New York on `D` under 23x5, the session close under rth.
- **The counterfactual is write-once.** `rth_counterfactual.run_pending` (the
  refresher's `rth_cf_step`, after the close) replays on completed RTH bars
  only and writes a `plan_rth_cf` row once the walk terminates;
  `PlanRthCfRepository.write_once` refuses a rewrite. `rth_pairs.decisive`
  (N = 100, seed 42) is a one-shot pre-registration:
  `scripts/reports/rth_cf_verdict.py --append` writes its verdict row once.
  Never re-run it, never lower N.
- **Complexity.** `PlanManager.poll` and `PlanManager._step_active` were over
  15 before v267 and may not grow; outside-regular rules live in
  `ext_feed.ExtFeedMixin` and named helpers.
```

Then, at the end of `## The full state machine now runs across the whole Berlin-local active window` (after the paragraph ending "the operator asked for it to be watched."), add:

```markdown
**Since v267, under `SESSION_MODEL=23x5`:** the poll gate is v266's
`is_market_live`, not the Berlin quiet window, and outside `regular` a stop is
no longer booked *at the stop* just because the previous poll was on the safe
side: the minute-bar and print-filter rules of § 23h plan lifecycle (v267)
decide. Under `rth` this section still describes the code.
```

- [ ] **Step 5: `docs/claude/architecture.md` — add the bullet after the v192 market-on-open bullet**

```markdown
- **23h plan lifecycle (v267).** Under v266's `SESSION_MODEL=23x5` every plan
  is modelled as the orders the broker rests through the night.
  `planning/ext_prints.py` (pure: print filter, `PrintObs`, minute-bar
  observations, fill prices) and `planning/ext_feed.py` (`ExtFeedMixin`, the
  outside-regular feeder over `router.minute_bars_since`) feed
  `PlanManager._stop_hit` / `_stop_fill` / `_target_hit` / `_target_fill`;
  `plan_manager.ext_phase` and `plan_manager.resting_model` are the only two
  predicates. `planning/net_r.py` books R once, net of frictions;
  `edge/issue_gate.py` rejects on heat (resting plans included) on every
  issue path and stamps `ext_eligible`; `edge/ext_brake.py` is the DB brake
  on extended-hours entries; `presentation/order_line.py` is the order line
  of the ticket and the trades API. Outside regular the live path diverges
  from the daily-bar simulator **by design**: `analytics/rth_counterfactual.py`
  (refresher `rth_cf.py`) replays each plan on RTH bars into `plan_rth_cf`,
  and `analytics/rth_pairs.py` pairs the arms for the one-shot N = 100
  verdict. The half-tick and strict-limit rules stay one copy in
  `backtesting/instrument/fills.py`. Traps: `known-traps.md` § 23h plan
  lifecycle (v267).
```

- [ ] **Step 6: The three skills**

`.claude/skills/alert-surface/SKILL.md` — in Step 1's command, append `"23h plan lifecycle"` after `"The market_data cache never self-heals"` (inside the same command line). Add two rows at the end of the `## Known wrong turns` table:

```markdown
| "I'll build the order line or the session text inside the embed" | `swingbot/core/presentation/order_line.py` (`order_lines`, `order_line_doc`) is the one source for the execution ticket and the `/api/v1/trades` `order_line`; `lifecycle_embeds.session_print_line` is the one fill/exit session line. A second copy drifts from the admin UI. |
| "A heat-blocked alert posts with size 0" | Since v267 a portfolio or correlated heat breach is rejected before the plan is stored (`plan rejected (portfolio heat)`); only the kill switch, and a race, still produce a size-0 alert. |
```

`.claude/skills/prod-incident/SKILL.md` — replace the row starting `| "no alerts, so the bot is broken" |` with:

```markdown
| "no alerts, so the bot is broken" | Quiet days are usually the 2% cap or, since v267, heat: grep `plan rejected (` (reasons include `portfolio heat`, `correlated heat`) before calling it a bug. No overnight fills: check `EXT_ENTRIES` and the extended-hours brake (`ext_brake` row, Risk page) first. |
```

`.claude/skills/risk-manager/SKILL.md` — replace the bullet `- A rejected plan logs why (the "plan rejected (" lines), so a quiet day caused by the cap is diagnosable.` with:

```markdown
- A rejected plan logs why (the "plan rejected (" lines, `portfolio heat` and `correlated heat` included since v267), so a quiet day caused by the cap or by heat is diagnosable.
- Heat at issue counts every resting (PENDING) plan at full planned risk, once (`swingbot/core/edge/issue_gate.py`); the extended-hours brake (`swingbot/core/edge/ext_brake.py`) turns overnight entries off for new plans after a run of overnight stop-outs and fails closed.
```

- [ ] **Step 7: `AGENTS.md` (Codex mirror of the two doc changes)**

Replace the `architecture.md` bullet with:

```markdown
- `architecture.md`: changing `swingbot/core`, plan engine, scan pipeline, the bear-regime shadow (v239, `BEAR_REGIME_MODE`; never a gate) or the v267 23h plan lifecycle (resting orders outside regular hours; `ext_phase` / `resting_model` are the only predicates).
```

Replace the `known-traps.md` bullet's last line `cap/clamp, the liquidity floor, production `.env` (never `sed -i`), the v245 analysis prefix cache (`ANALYSIS_CACHE`).` with:

```markdown
  cap/clamp, the liquidity floor, production `.env` (never `sed -i`), the v245 analysis prefix cache (`ANALYSIS_CACHE`), the v267 23h plan lifecycle (print filter, heat rejection at issue, the `ext_brake` row, the write-once RTH counterfactual).
```

- [ ] **Step 8: Regenerate the Codex skill mirror**

```bash
python scripts/dev/sync_codex.py
python scripts/dev/sync_codex.py --check
```

Expected: the second command exits 0; `git status --short .agents/` shows exactly the three skill copies.

- [ ] **Step 9: Run the check and the narrow tests**

Run the Step 1 script again. Expected: `OK`, exit 0. Then:

```bash
python scripts/dev/doc_section.py docs/claude/known-traps.md "23h plan lifecycle"
python scripts/dev/skill_citations.py
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
python scripts/dev/testrun.py file tests/hooks/test_doc_sections.py
python scripts/dev/testrun.py file tests/hooks/test_skill_citations.py
```

Expected: the section prints (exit 0); `skill_citations.py` exits 0; each test file `0 failed`.

- [ ] **Step 10: Commit (two scoped commits; each Claude setup change ships its Codex mirror in the same commit)**

```bash
git add docs/claude/known-traps.md docs/claude/architecture.md AGENTS.md
git -c user.email=caominhgiahuy@gmail.com commit -m "docs(v267): known traps and architecture for the 23h plan lifecycle (+ AGENTS.md)"
git add .claude/skills/alert-surface/SKILL.md .claude/skills/prod-incident/SKILL.md .claude/skills/risk-manager/SKILL.md .agents/skills/alert-surface/SKILL.md .agents/skills/prod-incident/SKILL.md .agents/skills/risk-manager/SKILL.md
git -c user.email=caominhgiahuy@gmail.com commit -m "docs(skills): align alert-surface, prod-incident, risk-manager with v267"
```

### Task V267-32b: Deploy runbook and the guide chapters

**Model:** sonnet — reader-facing guide prose under the guide's own lint (placeholders, anchors, no bare percent in chapters 7-9) plus an operator runbook; wording must match the shipped behaviour, not the spec.

**Files:**
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (a `**Rolling back past v267` paragraph directly above the line starting `**Rolling back past v209`; new `### v267 23h plan lifecycle rollout` directly above `## Not scheduled yet: the option-chain archive`)
- Modify: `docs/guide/03-pipeline.md` (§ Sizing and caps paragraph "Then the open book is checked", the "So a plan ends this stage" line, § Monitoring, § Close; `sources:`)
- Modify: `docs/guide/07-trade-plan.md` (§ Entry, § The stop never widens, § How a plan closes "Under the hood"; `sources:`)
- Modify: `docs/guide/08-sizing-risk.md` (§ Portfolio and correlated heat, § Drawdown throttle and kill switch, § Reject, clamp or size 0; `sources:`)
- Modify: `docs/guide/12-glossary.md` (Portfolio heat, Correlated heat, Size-0 alert; new `### Resting order` after `### Gap through the stop`; `sources:`)
- Regenerate: `frontend/src/app/workspaces/guide/guide-anchors.json` (`python scripts/dev/guide_anchors.py`, for the new glossary heading)

`reviewed_for` is **not** bumped here: `test_guide_content.py::version_problems` refuses a `reviewed_for` newer than `VERSION.json`'s bot, so V267-33 sets it on these four chapters after the release bump.

**Interfaces:**
- Consumes (names cited in `sources:` and "Under the hood"; all exist after V267-1..V267-31b): `issue_gate.issue_rejection`, `issue_gate.resting_rows`, `issue_gate.stamp_issue`, `issue_gate.log_rejection` (V267-17); `ext_brake.record_exit`, `ext_brake.ext_entries_effective` (V267-4); `plan_manager.resting_model` (V267-8); `PlanManager._stop_fill`, `PlanManager._target_fill` (V267-10); `ext_prints.quote_verdict`, `ext_prints.stop_fill_price`, `ext_prints.limit_fill_price` (V267-6, V267-7); `session_expiry.trade_date_end` (V267-14); risk payload keys `resting_heat`, `issue_heat` (V267-19); config `EXT_ENTRIES`, `EXT_PRINT_BAND_R`, `EXT_QUOTE_MAX_AGE_S`, `EXT_LOSS_STREAK` (V267-2).
- Produces: glossary anchor `resting-order` (linked from chapters 3 and 7). No code.

- [ ] **Step 1: Write the failing check**

```bash
python - <<'EOF'
import pathlib, sys
G = "docs/guide/"
need = {
    "docs/deploy/DEPLOY_HETZNER.md": ["### v267 23h plan lifecycle rollout",
        "**Rolling back past v267", "alembic downgrade v266_001", "| `EXT_LOSS_STREAK` | `4` |"],
    G + "03-pipeline.md": ["plan rejected (portfolio heat)", "glossary#resting-order",
                          "swingbot/core/edge/issue_gate.py:issue_rejection", "20:00 New York"],
    G + "07-trade-plan.md": ["glossary#resting-order", "09:30 New York opening auction",
                            "swingbot/core/planning/plan_manager.py:resting_model"],
    G + "08-sizing-risk.md": ["Three account-level brakes", "extended-hours brake",
                             "swingbot/core/edge/ext_brake.py:ext_entries_effective",
                             "issue_gate.issue_rejection"],
    G + "12-glossary.md": ["### Resting order", "A heat cap rejects the plan instead"],
}
gone = {
    G + "03-pipeline.md": ["([correlated heat](/insights/guide/glossary#correlated-heat)), the alert still posts"],
    G + "08-sizing-risk.md": ["the alert posts as a [size-0 alert]",
                             "Two account-level brakes exist in the code"],
    G + "12-glossary.md": ["is posted as a size-0 alert", "An alert a heat cap or the kill switch blocks"],
}
text = {p: pathlib.Path(p).read_text(encoding="utf-8") for p in set(need) | set(gone)}
bad = [f"missing {p}: {s}" for p, ss in need.items() for s in ss if s not in text[p]]
bad += [f"still there {p}: {s!r}" for p, ss in gone.items() for s in ss if s in text[p]]
print("\n".join(bad) or "OK")
sys.exit(1 if bad else 0)
EOF
```

- [ ] **Step 2: Run it to verify it fails**

Expected: exit 1, every `missing` and `still there` line listed.

- [ ] **Step 3: `docs/deploy/DEPLOY_HETZNER.md`**

Directly above the line starting `**Rolling back past v209` (if v266 put its own rollback paragraph there, above that one: v267 is undone first):

```markdown
**Rolling back past v267: downgrade first, from the new image.** Before
switching to an image older than v267, run from the image still running:

    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot alembic downgrade v266_001"

This drops `plan_rth_cf` (the RTH counterfactual rows are lost; the one-shot
comparison cannot be rebuilt for plans already closed). Then delete the brake
row, which an older image never reads but its JSON export may pick up:
`DELETE FROM killswitch WHERE key = 'ext_brake'`. The new plan doc fields
(`ext_eligible`, `fill_print`, `net_r_total`, ...) stay in stored plans and
older images carry them through untouched. `scripts/ops/rollback_to.sh` needs
no extra step.
```

Directly above `## Not scheduled yet: the option-chain archive`:

```markdown
### v267 23h plan lifecycle rollout

Deploy after v266 has run at least one trading day with its bar measurement
recorded (spec § Rollout). All four settings hot-reload
(`python3 scripts/ops/env_set.py <KEY> <value>` plus `docker compose kill -s HUP bot`);
none is in `.env` until changed, so the defaults apply.

| Setting | Default | Effect |
|---|---|---|
| `EXT_ENTRIES` | `on` | new plans rest their entry limit and targets outside regular hours; `off` keeps entries and targets in regular hours, stops still rest 23h. Reaches only plans issued afterwards. |
| `EXT_PRINT_BAND_R` | `0.10` | how far outside the NBBO, in R, a print may sit and still count |
| `EXT_QUOTE_MAX_AGE_S` | `60` | oldest quote that lets a print count without a second confirming poll |
| `EXT_LOSS_STREAK` | `4` | consecutive outside-regular stop-outs that set the extended-hours brake |

Before the first overnight session after the deploy, if the spec's
`## Results` has no provider-check table yet, run it (read-only, during an
`overnight` phase):
`bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - AAPL SPY NVDA" < scripts/ops/overnight_feed_check.py`.

The brake: the Risk page's "Resting orders" panel shows it and clears it
(`POST /api/v1/risk/ext-brake`). Read-only check:
`bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -c \"SELECT key, engaged, reason, engaged_at FROM killswitch\""`.
The counterfactual table fills after each close
(`SELECT count(*) FROM plan_rth_cf`); the verdict is
`scripts/reports/rth_cf_verdict.py` (spec § 6), whose `--append` runs once,
at N = 100.

Rollback order: (1) `EXT_ENTRIES off` plus SIGHUP (resting plans keep their
stamp; stops still rest 23h); (2) `SESSION_MODEL=rth` (v266) for the old
regular-hours model in full; (3) the previous image per
[Rolling back](#rolling-back), downgrading past v267 first.
```

Check the defaults in the table against `swingbot/config.py` (`git grep -n -A 3 "EXT_PRINT_BAND_R\|EXT_QUOTE_MAX_AGE_S\|EXT_LOSS_STREAK\|\"EXT_ENTRIES\"" swingbot/config.py`); if V267-2 shipped a different default, write the shipped one and change the Step 1 string to match.

- [ ] **Step 4: `docs/guide/03-pipeline.md`**

`sources:` — append three lines to the list:

```yaml
  - swingbot/core/edge/issue_gate.py:issue_rejection
  - swingbot/core/planning/ext_prints.py:quote_verdict
  - swingbot/core/planning/session_expiry.py:trade_date_end
```

Replace the paragraph starting `Then the open book is checked.` and the line after it (`So a plan ends this stage ...`) with:

```markdown
Then the open book is checked. Heat counts every open trade and every plan still waiting for its entry, each at its planned risk. When the new trade would push [portfolio heat](/insights/guide/glossary#portfolio-heat) over {{PORTFOLIO_HEAT_CAP_PCT}}, or put more than {{CORRELATED_HEAT_CAP_PCT}} of risk into one group of stocks that move together ([correlated heat](/insights/guide/glossary#correlated-heat)), the plan is rejected: the log reads `plan rejected (portfolio heat)` or `plan rejected (correlated heat)` and nothing posts. While the [kill switch](/insights/guide/glossary#kill-switch) is on, the alert still posts, flagged, with a suggested size of zero.

So a plan ends this stage in one of three ways: **rejected** (a broken rule or a full heat cap, logged as `plan rejected (` and never posted), **clamped** (posted with the stop moved in to the cap), or posted as a **size-0 alert** ([size-0 alert](/insights/guide/glossary#size-0-alert)) while the kill switch is on.
```

Replace the § Monitoring paragraph with:

```markdown
The plan manager checks every open plan about once a minute whenever US stocks trade: since December 2026 that is 23 hours a day on weekdays, from Sunday evening New York time. Outside regular hours the stop of every open trade is watched, and a plan issued while extended-hours entries were on also has its entry and targets watched, the way [resting orders](/insights/guide/glossary#resting-order) wait at a broker. A night-time price counts only when it sits inside the current bid and ask (widened a little), or, with no fresh quote, when two checks in a row agree; a price with no time stamp never counts. Trades on tickers not scanned for new entries that day are still checked. When price comes near the stop or a target, a notice goes to Discord.
```

At the end of the § Close paragraph (after the `gap through the stop` link sentence) add:

```markdown
A stop hit during the night is booked where a broker would fill it: at the stop when price reached it step by step, at the first price beyond it when price jumped past. Fill and exit messages name the session they happened in and the price that set them off. A plan good for one session is cancelled at 20:00 New York time, when that trading day's last session ends.
```

- [ ] **Step 5: `docs/guide/07-trade-plan.md`** (chapter 7: no bare percent sign anywhere)

`sources:` — append:

```yaml
  - swingbot/core/planning/plan_manager.py:resting_model
  - swingbot/core/planning/ext_prints.py:stop_fill_price
  - swingbot/core/planning/ext_prints.py:limit_fill_price
```

In § Entry, directly after the paragraph starting `A stop-entry or limit plan waits.` add:

```markdown
A limit plan issued while extended-hours entries are on is a [resting order](/insights/guide/glossary#resting-order): it waits through the night session too and fills at its limit, or at a better price when the market opens through the limit after a gap. Once it is open, its targets rest the same way. A stop-entry plan still fires only in regular hours, except a plan from the evening outlook, which rests from the moment it is issued. A Turtle Soup market plan waits for the 09:30 New York opening auction and fills there.
```

In the same section's "Under the hood", append the sentence:

```markdown
`plan_manager.resting_model(plan)` decides which legs rest outside regular hours; `issue_gate.stamp_issue` sets the plan's `ext_eligible` once, at issue, from the extended-hours entries setting and its brake.
```

In § The stop never widens, append to the paragraph starting `A stop is not a guaranteed exit price.`:

```markdown
At night the fill is the first price beyond the stop when price jumped past it, so a night gap shows as worse than −1R, the same as a gap at the open.
```

In § How a plan closes "Under the hood", replace the sentence `The plan manager steps every open plan on its regular live-price poll.` with:

```markdown
The plan manager steps every open plan on its live-price poll in every session the market trades; outside regular hours `PlanManager._stop_fill` and `PlanManager._target_fill` price a leg from the one-minute bars since the last poll, or from the poll price, marked sampled, when no fresh bars exist.
```

- [ ] **Step 6: `docs/guide/08-sizing-risk.md`** (chapter 8: no bare percent sign anywhere)

`sources:` — append:

```yaml
  - swingbot/core/edge/issue_gate.py:issue_rejection
  - swingbot/core/edge/issue_gate.py:resting_rows
  - swingbot/core/edge/ext_brake.py:ext_entries_effective
  - swingbot/core/edge/ext_brake.py:record_exit
```

§ Portfolio and correlated heat — replace its first two paragraphs and the "Under the hood" paragraph with:

```markdown
[Portfolio heat](/insights/guide/glossary#portfolio-heat) is what every open paper trade would lose at its original stop, plus what every plan still waiting for its entry would lose at its planned stop, added up, as a share of the account. A waiting plan that already has its paper trade counts once. Before a plan is issued, the scan adds one more trade at the risk per trade; if the total would pass {{PORTFOLIO_HEAT_CAP_PCT}}, the plan is [rejected](/insights/guide/glossary#rejected-plan) and nothing posts. The Risk page shows open heat and, in its Resting orders panel, the waiting plans' share.

[Correlated heat](/insights/guide/glossary#correlated-heat) is the same sum over the open trades and waiting plans whose daily returns over the last {{correlation.window}} correlate above {{correlation.threshold}} with the new ticker. With the new trade added it may not pass {{CORRELATED_HEAT_CAP_PCT}}; past it, the plan is rejected too. Three trades in stocks that move together are close to one trade at three times the size, which is why this cap is tighter. In the scan, a pair with too little shared price history counts as not correlated.

<details><summary>Under the hood</summary>

Before a plan is stored, `issue_gate.issue_rejection` re-reads the open trades and adds the waiting plans (`issue_gate.resting_rows`; trades logged earlier in the same scan count, and a waiting plan with a paper trade counts once), then calls `heat.heat_check` and `correlation.cluster_check`. A breach returns `portfolio heat` or `correlated heat`, logged by `issue_gate.log_rejection`. The confluence scan, the short lane, the evening outlook and the strategy pass all call it. The Risk page reads `portfolio_state.open_heat_state`, built on the same `heat.open_heat`, and the payload's `resting_heat` and `issue_heat`.

</details>
```

§ Drawdown throttle and kill switch (keep the heading) — replace `Two account-level brakes exist in the code; only the kill switch acts on alerts today.` with `Three account-level brakes exist in the code; the kill switch and the extended-hours brake act on alerts today.` After the kill-switch paragraph (ending `its stored state rules.`) add:

```markdown
The extended-hours brake is narrower. After a run of stop-outs outside regular hours in a row (the length is a setting), new plans stop resting their entries outside regular hours; plans already issued keep their orders, and every stop still rests through the night. A notice goes to Discord when it sets, and only a person clears it, from the Risk page. With the extended-hours entries setting off, it has nothing to stop.
```

In that section's "Under the hood", append:

```markdown
`ext_brake.record_exit` counts the streak after each exit; `ext_brake.ext_entries_effective` is read at issue and reads as off when the brake cannot be read. The brake is a second row (`ext_brake`) of the kill switch's table, never a settings file edit.
```

§ Reject, clamp or size 0 — in the table, the `reject` row's "When" cell becomes `the plan broke a rule: a stop beyond the cap with clamping off, no target that pays for the risk, a wide-stop plan that cannot size to its fixed dollar risk, or portfolio or correlated heat over its cap`; the `size 0` row becomes `| size 0 | the kill switch, or rarely a heat cap filled by another alert in the same moment | the alert posts flagged, with a suggested size of zero |`. Replace `A size-0 alert carries one of these headlines:` with `A size-0 alert carries one of these headlines (the two heat ones only in that rare case):`. In its "Under the hood", append:

```markdown
Heat rejections come from `issue_gate.issue_rejection`, before the plan is stored.
```

- [ ] **Step 7: `docs/guide/12-glossary.md`**

`sources:` — append `  - swingbot/core/edge/issue_gate.py:issue_rejection`.

Replace the three bodies:

```markdown
### Portfolio heat

The total risk of every open trade at its stop and every plan waiting for its entry at its planned stop, as a share of the account. A new plan that would push it over {{PORTFOLIO_HEAT_CAP_PCT}} is rejected and never posted. The Risk page shows the same figure.

### Correlated heat

The risk sitting in one group of stocks whose daily returns correlate above {{correlation.threshold}} over {{correlation.window}}, capped at {{CORRELATED_HEAT_CAP_PCT}} of the account. A new plan past it is rejected.

### Size-0 alert

An alert the kill switch blocks. It still posts, flagged, with a suggested size of zero, so you see what the pause cost. A heat cap rejects the plan instead.
```

After the `### Gap through the stop` entry add:

```markdown
### Resting order

An entry, stop or target order that waits at the broker and fills by itself when price reaches it, at any hour the market trades. US stocks trade 23 hours a day on weekdays, so the bot books every open plan's stop, and for a plan issued with extended-hours entries on also its entry and targets, as resting orders around the clock.
```

- [ ] **Step 8: Regenerate the anchor fixture**

```bash
python scripts/dev/guide_anchors.py
git status --short frontend/src/app/workspaces/guide/guide-anchors.json
```

Expected: the fixture is modified and gains `resting-order`.

- [ ] **Step 9: Run the check and the narrow tests**

Run the Step 1 script again. Expected: `OK`, exit 0. Then:

```bash
python scripts/dev/testrun.py file tests/admin/test_guide_content.py
```

Expected: `0 failed` (placeholders, headings, sources, bare percent, anchor fixture). A `sources` failure names a symbol an earlier task renamed: cite the real one.

- [ ] **Step 10: Commit (two scoped commits)**

```bash
git add docs/deploy/DEPLOY_HETZNER.md
git -c user.email=caominhgiahuy@gmail.com commit -m "docs(deploy): v267 rollout settings, brake and rollback past v267"
git add docs/guide/03-pipeline.md docs/guide/07-trade-plan.md docs/guide/08-sizing-risk.md docs/guide/12-glossary.md frontend/src/app/workspaces/guide/guide-anchors.json
git -c user.email=caominhgiahuy@gmail.com commit -m "docs(guide): heat rejects at issue, resting orders 23h, the extended-hours brake (v267)"
```

### Task V267-33: Release: version bump and the pre-registration row

**Model:** haiku — a CLI call, a version bump by the documented recipe and a regeneration; no judgement beyond copying the frozen text below.

**Files:**
- Modify: `docs/superpowers/results/preregistration-ledger.jsonl` (one appended row, through the CLI, never by hand)
- Modify: `docs/superpowers/specs/2026-12-04-v267-23h-plan-lifecycle-design.md` (`## Results`: one entry, directly above `## Panel review`)
- Modify: `VERSION.json` (bot minor, ui minor, from whatever it says at execution — Handoff 9)
- Regenerate: `swingbot/admin/version_history.json` (`python scripts/dev/build_version_matrix.py`)
- Modify: `docs/guide/03-pipeline.md`, `docs/guide/07-trade-plan.md`, `docs/guide/08-sizing-risk.md`, `docs/guide/12-glossary.md` (`reviewed_for:` only, to the new bot version)

**Interfaces:**
- Consumes: `scripts/reports/preregistration_ledger.py` (CLI, `stats.append_ledger_row` refuses a duplicate id); V267-26b's verdict row id `v267-23h-vs-rth-verdict` and `SPEC_RECORD` (the spec path below); V267-1's `## Results` section in the spec; V267-32b's chapter edits.
- Produces: ledger row id `v267-23h-vs-rth`, verdict `OPEN` (frozen before any pair is read). The verdict is never an edit of this row: it is the second row `v267-23h-vs-rth-verdict`, appended once by `python scripts/reports/rth_cf_verdict.py --append` at N = 100.

- [ ] **Step 1: Write the failing check**

```bash
python - <<'EOF'
import json, pathlib, sys
LEDGER = pathlib.Path("docs/superpowers/results/preregistration-ledger.jsonl")
SPEC = pathlib.Path("docs/superpowers/specs/2026-12-04-v267-23h-plan-lifecycle-design.md")
rows = [json.loads(l) for l in LEDGER.read_text(encoding="utf-8").splitlines() if l.strip()]
row = next((r for r in rows if r["id"] == "v267-23h-vs-rth"), None)
bad = []
if row is None:
    bad.append("ledger row v267-23h-vs-rth missing")
else:
    want = {"verdict": "OPEN", "instrument": "v2", "n": None, "exp_r": None, "p": None,
            "record": str(SPEC).replace("\\", "/"), "data_source": "alpaca"}
    bad += [f"row {k}={row.get(k)!r}, want {v!r}" for k, v in want.items() if row.get(k) != v]
    if not pathlib.Path(row["record"]).exists():
        bad.append("row record path does not exist")
    for frag in ("N = 100", "seed 42", "10,000", "wholly below zero", "EXT_ENTRIES off"):
        if frag not in row["hypothesis"]:
            bad.append(f"hypothesis lacks {frag!r}")
if any(r["id"] == "v267-23h-vs-rth-verdict" for r in rows):
    bad.append("verdict row already present: the comparison was run early")
spec = SPEC.read_text(encoding="utf-8")
results = spec[spec.index("## Results"):spec.index("## Panel review")]
if "`v267-23h-vs-rth`" not in results:
    bad.append("spec ## Results does not name the OPEN row")
print("\n".join(bad) or "OK")
sys.exit(1 if bad else 0)
EOF
```

- [ ] **Step 2: Run it to verify it fails**

Expected: exit 1 with `ledger row v267-23h-vs-rth missing` and `spec ## Results does not name the OPEN row`. If it raises `ValueError: substring not found`, V267-1's `## Results` section is missing: stop and report.

- [ ] **Step 3: Append the OPEN row through the CLI**

```bash
python scripts/reports/preregistration_ledger.py \
  --id v267-23h-vs-rth \
  --hypothesis "23h resting orders vs the RTH counterfactual (v267 spec § 6): at N = 100 terminated, non-sampled pairs in the union population, paired net R (live - RTH, both net of the same frictions) with week_cluster_bootstrap_sums, seed 42, 10,000 resamples, 95% CI; CI wholly below zero turns EXT_ENTRIES off (entries and targets in regular hours, stops stay 23h), otherwise 23h stays. One shot: no re-run, no smaller N; verdict as row v267-23h-vs-rth-verdict" \
  --instrument v2 --n null --exp-r null --p null --verdict OPEN \
  --record docs/superpowers/specs/2026-12-04-v267-23h-plan-lifecycle-design.md \
  --data-source alpaca
```

Expected: `v267-23h-vs-rth: verdict OPEN, p=null, BH q=n/a (no p-value) across ...`. `refused: ...` means the id exists already: do not retry with another id; read the existing row and report.

- [ ] **Step 4: The spec's `## Results` entry**

Insert directly above `## Panel review` (replace `<today>` with the date the row was written):

```markdown
**Pre-registration frozen (<today>, V267-33).** Ledger row `v267-23h-vs-rth`
(verdict `OPEN`, instrument `v2`, data source `alpaca`) fixes the one-shot
comparison of § 6 before any pair is read: N = 100 terminated, non-sampled
pairs in the union population; paired net R (live − RTH counterfactual) with
`week_cluster_bootstrap_sums`, seed 42, 10,000 resamples; CI wholly below zero
→ `EXT_ENTRIES=off`, otherwise 23h stays. The counterfactual table
`plan_rth_cf` fills after each close (refresher `rth_cf_step`); the Insights
tab "23h vs RTH" shows the arms meanwhile. At N = 100,
`python scripts/reports/rth_cf_verdict.py --append` writes the verdict as the
second row `v267-23h-vs-rth-verdict`; its figures (mean paired net R, CI,
dollars at fixed risk, worst single loss in R, max drawdown by arm) are added
here then. No re-run, no smaller N.
```

- [ ] **Step 5: Run the check, then commit the frozen row**

Run the Step 1 script again. Expected: `OK`, exit 0. Then:

```bash
python scripts/dev/testrun.py file tests/backtesting/test_instrument_stats_ledger.py
git add docs/superpowers/results/preregistration-ledger.jsonl docs/superpowers/specs/2026-12-04-v267-23h-plan-lifecycle-design.md
git -c user.email=caominhgiahuy@gmail.com commit -m "docs(v267): pre-register the 23h-vs-RTH comparison (ledger row v267-23h-vs-rth, OPEN)"
```

Expected: `0 failed`.

- [ ] **Step 6: Bump `VERSION.json` — bot minor, its own commit**

This goes last, after every other V267 commit is in. Read the current values first; never hard-code them (ui 1.55.0 / bot 2.20.6 when this plan was written, already ahead of the spec's version line):

```bash
git show HEAD:VERSION.json
python - <<'EOF'
import datetime, json, pathlib
p = pathlib.Path("VERSION.json")
v = json.loads(p.read_text(encoding="utf-8"))
major, minor, _ = (int(x) for x in v["bot"].split("."))
v["bot"] = f"{major}.{minor + 1}.0"
v["bot_updated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H-%M-%S")
p.write_text(json.dumps(v, indent=2) + "\n", encoding="utf-8", newline="\n")
print("bot", v["bot"])
EOF
git add VERSION.json
git -c user.email=caominhgiahuy@gmail.com commit -m "release(bot): <new bot> -- 23h plan lifecycle: resting orders, print filter, heat at issue, RTH counterfactual (v267)"
```

Replace `<new bot>` with the printed version. `git diff HEAD~1 -- VERSION.json` must show only `bot` and `bot_updated` changed.

- [ ] **Step 7: Bump `VERSION.json` — ui minor, its own commit**

```bash
python - <<'EOF'
import datetime, json, pathlib
p = pathlib.Path("VERSION.json")
v = json.loads(p.read_text(encoding="utf-8"))
major, minor, _ = (int(x) for x in v["ui"].split("."))
v["ui"] = f"{major}.{minor + 1}.0"
v["ui_updated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H-%M-%S")
p.write_text(json.dumps(v, indent=2) + "\n", encoding="utf-8", newline="\n")
print("ui", v["ui"])
EOF
git add VERSION.json
git -c user.email=caominhgiahuy@gmail.com commit -m "release(ui): <new ui> -- order line, 23h vs RTH tab, resting heat and brake on the Risk page (v267)"
```

- [ ] **Step 8: Regenerate the version matrix (after both bumps are committed)**

```bash
python scripts/dev/build_version_matrix.py
python scripts/dev/testrun.py file tests/scripts/test_build_version_matrix.py
git add swingbot/admin/version_history.json
git -c user.email=caominhgiahuy@gmail.com commit -m "chore(release): bot <new bot>, ui <new ui> -- 23h plan lifecycle (v267): regenerate version_history.json"
```

Expected: `0 failed`; `git grep -n '"uncommitted"' swingbot/admin/version_history.json` prints nothing.

- [ ] **Step 9: Guide chapters reviewed for the new bot version**

Set `reviewed_for:` to the new bot version in the front matter of `docs/guide/03-pipeline.md`, `docs/guide/07-trade-plan.md`, `docs/guide/08-sizing-risk.md` and `docs/guide/12-glossary.md` (V267-32b changed their text; the check refuses a version newer than `VERSION.json`, which is why it waits until now):

```bash
python - <<'EOF'
import json, pathlib, re
bot = json.loads(pathlib.Path("VERSION.json").read_text(encoding="utf-8"))["bot"]
for name in ("03-pipeline", "07-trade-plan", "08-sizing-risk", "12-glossary"):
    p = pathlib.Path(f"docs/guide/{name}.md")
    text, n = re.subn(r"(?m)^reviewed_for: .*$", f"reviewed_for: {bot}", p.read_text(encoding="utf-8"), count=1)
    assert n == 1, p
    p.write_text(text, encoding="utf-8", newline="\n")  # keep LF on Windows
    print(p, bot)
EOF
python scripts/dev/testrun.py file tests/admin/test_guide_content.py
git add docs/guide/03-pipeline.md docs/guide/07-trade-plan.md docs/guide/08-sizing-risk.md docs/guide/12-glossary.md
git -c user.email=caominhgiahuy@gmail.com commit -m "docs(guide): chapters 3, 7, 8, 12 reviewed for bot <new bot> (v267)"
```

Expected: `0 failed`. No task runs the full suite: CI runs it after the push and the releasing session watches it to green (`working-conventions.md` § Pipeline watch).
