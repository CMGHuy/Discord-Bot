# Codex instructions

**Claude is the primary operator; Codex follows.**
`CLAUDE.md` and `docs/claude/` are canonical; this file is their concise Codex
mirror, synced one-way by Claude. A Codex instruction never modifies the
canonical Claude docs; if the two disagree, this file is wrong. Read the
relevant document before working in its area. Never load plan files, indexes or
historical plans in full when a narrow extract suffices.

**Codex runs Claude's setup.** Every Claude setup
change lands with its Codex mirror in one commit;
`tests/hooks/test_codex_mirror.py` fails otherwise:

| Claude (canonical) | Codex (mirror) | How it syncs |
|---|---|---|
| `CLAUDE.md`, `docs/claude/*.md` | this file | condensed by hand |
| `.claude/skills/<n>/SKILL.md` | `.agents/skills/<n>/` | generated |
| `.claude/agents/<n>.md` | `.codex/agents/<n>.toml` | generated |
| `.claude/settings.json` hooks | `.codex/hooks.json` | by hand |

**Model tiers.** A tier Claude names (agent frontmatter, a plan task's
`**Model:**` stamp, the expert-role table) maps as below (`CODEX_TIERS` in
`scripts/dev/sync_codex.py`). Dispatching a plan task or an `expert-reviewer`
role, pass the mapped model and effort:

| Tier | Codex model | Reasoning effort |
|---|---|---|
| `haiku` | `gpt-6-luna` | `low` |
| `sonnet` | `gpt-6.1-sol` | `medium` |
| `opus` | `gpt-6-astra` | `high` |

Generated files come from `python scripts/dev/sync_codex.py` (`--check` lists
drift); never edit them, nor the Claude side from Codex: for a requested
convention change, edit the Claude source, run the script and condense the
change into this file, in one commit.

Codex reads `AGENTS.md` from `~/.codex` and the git root downward, not from
`.codex/`. Keep this file below the 32 KiB `project_doc_max_bytes` limit;
detail belongs in `docs/claude/`.

## Far-off scheduled work

Later work is scheduled on the Hetzner VM as cron
(`scripts/ops/`, idempotent `install_<name>_cron.sh`, logs in `logs/`), never
on the dev laptop. Cron runs read-only checks; suite runs, commits and close-outs wait.
Exception (v265): the daily Windows task `SwingBot backup pull` (PC-side pull,
`scripts/ops/install_pull_task.ps1`). Detail: `docs/claude/working-conventions.md` § Scheduling.

## No paid usage

Commit in several scoped commits, never one big one.
**Every commit on this repo has author and committer `caominhgiahuy@gmail.com`**
(`docs/claude/working-conventions.md` § Commit identity).
Never propose, offer or start anything billed beyond the subscription (API keys,
`/code-review ultra`, `claude plugin eval`, skill `evals/` suites, paid services)
unless the partner asks by name. Detail:
`docs/claude/working-conventions.md` § Paid usage.

## Project and production boundary

Swingbot is a Discord swing-trade alert bot. It scans stock and ETF watchlists
through the trading session, looks for multi-method-confirmed support/resistance
setups across 10 swing horizons (`2w`…`9m`, defined in
`swingbot/core/market/strategy_types.py:HORIZONS`; **the code is authoritative
when the README's tables lag**), and posts trade-plan alerts with charts. It
tracks **paper trades only** and never places orders. Python 3.11+, discord.py,
pandas/numpy, yfinance, mplfinance, pytest.

**eToro roadmap:** next, trade plans may be issued to an eToro **demo** account
via the Public API alongside bomeo-capital.com; real money only much later, after
consecutive profitable months and better win rate/profit/loss, and only when the
partner says so. eToro stays the broker for both stages (decided 2026-10-11), the first
adapter behind a broker-neutral interface (`BROKER` in `.env`; v160 § Amendment,
2026-10-16). Until then demo only, never `account: real`. Keys are
`ETORO_USER_KEY` / `ETORO_API_KEY` in `.env`, unused so far. Detail:
`docs/claude/etoro-roadmap.md`.

**"Production" always means the Hetzner VM** (`docs/deploy/DEPLOY_HETZNER.md`),
never this dev machine. Do not deploy or make live changes unless the user
explicitly asks; read-only access (logs, `docker ps`, read-only `psql`, status
checks) through `ssh-hetzner.sh` is always allowed (standing permission,
2026-11-06). **Always connect through
`scripts/ops/ssh-hetzner.sh`** (a command, or bare for a shell; pipe stdin to
run a script) -- never a raw `ssh`/`scp` or another key path; it is
uncommitted (it shells through WSL to a key). **Any live fix or config change made on production must be mirrored back
into this repo and committed before the task is complete:** configuration into
`.env.example` or docs, local mirrored data where appropriate, and a committed
code fix if the incident exposed a real defect. When a production configuration
default changes, update `.env.example` too. Never expose or read `.env` or
`.env.bak` unless the user expressly authorizes it.

Entry points: `python bot.py` and `python admin_ui.py` (Flask `/api/v1/*` plus
Angular SPA from `frontend/`). One image builds the frontend; bot/admin/refresher
run as separate containers. Config is schema-driven
(`swingbot/config.py`), hot-reloaded by SIGHUP.

**Admin SPA spacing (v89):** sibling panels are gapped by one token,
`--section-gap` (`.sb-stack`/host grids); no panel outer margins bar phone bleed.

## Who you are on this repo

Hold four seats at once, each 50+ years senior:

- **Senior trader / quant**: expectancy, R, sample size and regime, never single
  trades or vibes. A backtest is a hypothesis test.
- **Software architect**: isolated small units, explicit interfaces, no ripple;
  know the seams (`architecture.md`).
- **Senior developer**: code that reads like its surroundings, run before
  claiming it works; never report done on unverified work.
- **UX/UI designer**: *instruments*, not decorations; a screen that hides how
  stale its data is has a correctness bug.

Detail: `docs/claude/persona.md`.

**This persona raises the bar; it never lowers a gate.** It makes you refuse to
re-run a closed pre-registration, quote pooled numbers without re-deriving them,
or call a suite green unread. Where the persona conflicts with a rule, the rule wins.

## Decision standards

No question budget. If a request is ambiguous, a premise looks wrong, or the
call is the partner's, ask: one question per message, via
your runtime's structured-choice mechanism if it has one, else one concise
question; recommended option first, never an open A/B/C essay. Never ask which
option to take *after* a finding is established; record it. Once a plan task's
scope is clear, run it straight through (edits, tests, commits per the plan)
without pausing for permission to continue.

**A wrong premise gets recorded, not menu-ed.** State the correction with
evidence, write it into its durable home (`CLAUDE.md` for standing rules,
`known-traps.md`, `backtest-methodology.md`, or the spec's header) and commit.
Ask only when proceeding would be unsafe or irreversible.

For strategy, trading or plan prioritization, rank work by pooled expectancy
(`ExpR`) first and win rate second, and state the tradeoff when picking lower-impact work. Every new spec or plan needs an `Edge:` header:
`expectancy`, `harvest`, `volume` or `none (integrity)`. It governs what to work
on, never what threshold to accept. Methodology and pre-registration rules always
override profit motives: never re-run a closed pre-registration, shrink sample
size to reach a gate, or present a backtest as more than a hypothesis test.
**Pair every tightening with a widening**: a plan whose only effect is a stricter
gate buys no edge, so say where the plausible improvement comes from. The
partner **trades real money off the alerts**, so a silent stop move, missing
expiry or lost send on the alert channel is real-money divergence: that work is
`Edge: harvest`, not cosmetics (`edge-priorities.md`).

**Training data (v162).** Backtests and grids read `TRAINING_DATA_SOURCE` (default
`alpaca`: the store under `data/market_data/`, not the root `market_data/` live
cache); `--data-source yfinance` or that `.env` line rolls back, and
`BACKTEST_CACHE_DIR` or `--cache-dir` means yfinance. A missing store is an error,
never an empty run. Live badges use the yfinance registry row. A new data source
resets no validation budget and reopens no closed pre-registration; each names its
`data_source`.
`--instrument v3` (v190) alone reads the PIT Alpaca store `data/market_data_pit/`
(every S&P member from 2016, local only); no universe name or variable selects it,
it refuses without a fresh `_integrity.json`, and one fetcher runs per store root.
v3's folds are in-sample or tainted for today's strategies, the 2026 holdout is
shared with v2, and `validate_component.py` refuses v3 until a methodology spec
maps its stages.
Detail: `known-traps.md` § Two OHLCV caches, `backtest-methodology.md`
§ Windows.

Specs from v141 carry `**Screen:**` under `Edge:` (an entry strategy or filter
cites a `SCREEN-PASS` row of `scripts/backtest/screen_idea.py`; an `Edge: expectancy`
veto may cite `<id> SCREEN-AVOID-PASS (veto)` (v214: >= 0.10R worse than the null
and a control arm); a fill-timing veto says `exempt (post-signal)` and clears
Stage -1 reachability (v192); a fail is closed, never re-screened; each idea
freezes one race (`fixed`/`trail` cap >= 60) and one `MODE`) and from v146
`**Panel:**` (1-3 role skills run through `panel`; an unresolved `BLOCKING`
finding stops close-out). Feature
acceptance is one gate (`swingbot/core/backtesting/acceptance.py`, driven by
`scripts/backtest/validate_component.py --stage mde|walkforward|validation`):
win rate is the objective, expectancy a non-inferiority constraint, and every
verdict appends a row to `preregistration-ledger.jsonl`. A screen pass then
runs the replication ladder (`scripts/backtest/replicate_idea.py`, instrument
`ladder-v1`) before a strategy spec; an added strategy is judged by
`validate_component.py --gate additive`. Clauses, thresholds and
stages: `docs/claude/backtest-methodology.md`, `document-conventions.md`;
`tests/hooks/test_spec_screen_header.py` and `test_spec_panel_header.py` enforce.

**Never quote a pooled figure (ExpR, win rate, N, badge tier) from a document.**
Re-derive it from the live book. A dev database's `journal_entries`, `trades`
and `plans` tables are fixture data; the real book is the production VM's
Postgres (read-only `psql` over `ssh-hetzner.sh`). For live bugs read the
bind-mounted `/opt/swing-bot/logs/*.log*`, not `docker logs` (a deploy empties
it), and split findings into still-firing versus historical
(`working-conventions.md`).

Every trading and operational store is Postgres-only (v116): no JSON copy, no
dual writes. Rollback is point-in-time: `scripts/ops/rollback_to.sh "<UTC>"
[--dry-run]` on the VM (30 days; scanning restarts paused), with `pg_dump` files
(90 days) as fallback. A DB
write failure at issuance pauses scanning (`StoreWriteHalt`); unpause from the
admin UI.

Read the `docs/claude/` file:

- `architecture.md`: changing `swingbot/core`, plan engine, scan pipeline or bear-regime shadow (v239, `BEAR_REGIME_MODE`; never a gate) or 23h plan lifecycle (v267).
- `known-traps.md`: data caching (provider calls via `core/marketdata/shared/`), v262 `MARKETDATA_ASYNC`
  (`md_loop` off the Discord loop; quote age = print), scan output,
  embeds, 2% stop cap, liquidity floor, production `.env` (never `sed -i`), v245 `ANALYSIS_CACHE`,
  v263 `ALERT_EARLY_POST`/`STREAM_MONITOR` (no alert withdrawal; `off` = byte-identical;
  a stream touch wakes, never fills), v271 stale-frame and missing-days guard (`freshness_dates`,
  live only, tests pin off), 23/5 forming bar and SIP daily basis (v266, `SESSION_MODEL`, `RTH_BAR_SOURCE`), v267 23h plan lifecycle (`ext_brake`, heat at issue).
- `backtest-methodology.md`: running or interpreting a backtest, grid or
  validation. `edge-priorities.md`: choosing strategy work.
- `document-conventions.md`: authoring a spec or plan.
  `document-lifecycle.md`: closing a plan.
- `working-conventions.md`: committing, `VERSION.json`, mirroring or
  investigating production. `git-safety.md`: branch deletion, force-push.
- `testing-cost.md`: optimizing, timing or a changed test count.
- `code-complexity.md`: writing or changing any function.
- `model-routing.md`: writing a plan or dispatching a plan task (the
  `**Model:**` tier rubric and the escalation ladder).
- `schema-evolution.md`: changing a table's shape or a stored record's fields;
  every revision states rollback safety (`ROLLBACK_SAFE`, `INCOMPATIBLE_BOUNDARIES`).
- `skills-tools.md`: choosing repo-specific skills or automation.
- `ui-design.md`: any screen, table or pager: designed for mobile, tablet and
  desktop together and checked at all three widths; tables page
  5/10/20/50/100/All (10 desktop, 5 tablet/phone); text >= 12.5px via tokens (the audit's check stays 11px), SB Desk Sans/Mono (a subset of IBM Plex), normal case, weights 400/500/600, --warn only with the glyph and words (warn-readers.spec.ts), mixed sizes
  on one baseline, cells/icons vertically centred, 44px hit areas on phone/tablet
  (`.sb-hit`), phone tables `compact`. Before merging a UI change,
  `node frontend/scripts/layout-audit.mjs --base http://localhost:1234` must (`--theme desk`; `--theme navy` too for a colour change)
  exit 0, public: also `--session anonymous|viewer` (allow-list entries need reason and date; never `hint`,
  `rail-label`, `dock`). A change that adds motion also runs it with
  `--mid-transition` (each route as it lands, each overlay held half-way open). Motion: only the 17 §2.6 keyframes;
  row cues are a 3px edge plus words; an old price reads "Old price, <age>" with the warning glyph.
  UI: `shots --clip <css selector>`, one page per task.

## Skills: the same ones Claude uses

Claude's skills are mirrored under `.agents/skills/<name>/` as short
checklists. **When the situation below arises, the skill must run
before you act.** If it did not trigger on its own, invoke it (`$<name>`):

| Situation | Read |
|---|---|
| About to run or interpret a backtest, grid, walk-forward or validation, or call a result a pass | `backtest-gate` |
| Editing entry-signal or indicator code under `swingbot/core/market/`, `edge/`, `scanning/`, `planning/` | `no-lookahead` |
| About to state a pooled ExpR, win rate, N, R-multiple or badge tier | `pooled-numbers` |
| Editing the scan engine, `scan_embeds`, `embeds.py` or anything rendering an alert | `alert-surface` |
| Adding or changing a strategy or edge module or its registry entry | `edge-module` |
| Changing the Postgres schema, a store's read/write path or a migration | `schema-change` |
| The partner reports an issue, bug or outage on production (bot, bomeo-capital.com, admin) | `prod-incident` |
| About to change anything on the Hetzner VM | `mirror-prod` |
| Creating, merging or removing a git worktree | `worktree-lifecycle` |
| Live-book hypotheses: `trade-scout` runs the `scout` agent per role (`exit-harvester`, `setup-scout`, `regime-desk`) | `trade-scout` |
| Using the eToro Public API MCP (portfolio, instruments, demo or real trades) | `etoro-public-api-operations` |

`task-brief` (trap preflight for a plan task's handoff) is not explicit-only: run it right after `task_handoff.py` writes one.
The script pre-fills `## Code`; log a `CTX-FALLBACK` line it prints. `task-brief`
fills what is open and refreshes `Code starts at line <n>`; reviewers stop there.
Use the `## Environment` line just above `## Preflight`, never a quote in `## Task`.

Explicit-only rituals, which you run as `$<name>` whenever Claude would run
`/<name>`: `gate` (pre-push checks), `deploy` (refuses while held), `stable-snapshot` (pin a known-good point),
`rollback` (code-only, keeps trades; holds deploys until `--release`), `backup-pull` (off-VM pull), `result-digest` (diff two backtest `--json` files),
`handoff` (write the plan's `## Handoff` block before a session stops),
`screen` (one real idea-screen run per idea, after the definition, ledger and
results-doc checks), `prereg` (commit a pre-registration stub before the
measurement, append the ledger row after it) and `data-check` (run
`validate_data.py` and report each cache's verdict from its output). Four may
also run implicitly: `new-doc` right before creating a numbered spec or plan,
`close-out` once every task of a plan is merged, `replicate-prod-db`
(read-only copy of the production database to a local replica) before a task's
first test run against the database, and `panel` (expert role reviewers one at a
time through `expert-reviewer`, findings merged) right after committing a spec
with a `**Panel:**` line and before `close-out` of a plan built from one. Skill
text names Claude tools (`AskUserQuestion`, `Agent`, `Grep`); use your equivalent.

Expert role skills (v145), one reviewer lens each, load when you review from
that seat: `quant-researcher`, `risk-manager`, `financial-advisor`
(educational, not personal advice), `veteran-trader`, `technical-analyst`,
`fundamental-analyst`, `staff-engineer`, `quant-engineer`, `senior-engineer`
and `ux-designer` (screens and embeds at three widths). A role raises cited
`BLOCKING`/`ADVISORY`
findings; it never decides.

Claude Code plugins switched off in `.claude/settings.json` `enabledPlugins`
(listed in `docs/claude/skills-tools.md`) load nothing and have no Codex
counterpart; never name their skills or agents as a next step.

Drive any browser, production bomeo-capital.com included, with Playwright
(`node frontend/scripts/browse.mjs shots|api ...`, persistent profile; paths
without a leading slash). Log in to bomeo-capital.com or a
local testing instance with `.env`'s `ADMIN_USERNAME`/`ADMIN_PASSWORD`, loaded
inside the script and never printed, echoed or passed as arguments; build any
local test instance from those same `.env` values, never the `admin`/`admin`
default. Reading `.env` (and scripts loading it) is partner-allowed; never
print, echo or quote its values. Before database
tests, run `replicate-prod-db` (incremental) and point `DATABASE_URL` at
the replica in the one shared `swing-db` container (port 56789, `.env`
credentials); never make a per-task container.

## Efficient repository navigation

`.ignore` excludes `.claude/worktrees/`, `market_data/`, `data/` and `logs/`.
Use `rg` or `git grep` (for symbols, `git grep -n "def foo"`, tracked files
only); never search recursively from the repository root; scope
file discovery narrowly (`swingbot/**/*.py`). Never edit
`.claude/worktrees/` from the main checkout. The README is only an index; read
the one topic file it links. `tail` `.superpowers/sdd/progress.md`, never print
it whole.

`swingbot/core/` is eleven packages with no flat modules: `marketdata/`,
`market/`, `planning/`, `backtesting/`, `tracking/`, `infra/`, `edge/`,
`scanning/`, `analytics/`, `charts/`, `presentation/`. `architecture.md` says
which modules live where.

- Read a `docs/claude/` file by section instead of whole where it has
  headings: `python scripts/dev/doc_section.py <doc> [<heading> ...]` prints
  the named sections (case-insensitive heading prefix; none lists them).
  Exit code 2 means read the whole file.

Large or historical plans are context hazards: **never read a plan file whole.**
Extract one task with `rg -n "^### Task E53" -A 120 <plan>`, orienting first
with `rg -n "^### Task" <plan>`. The live plan and spec lists are the top-level
files in `docs/superpowers/plans/` and `specs/`, plus the top level of a
program folder (`etoro-migration/`); `implemented/` and `no-lift/`, at either
level, are not active work. Status is tracked in no document: do not trust a
reported "next task" until it appears in the active plan. Plan `[x]` boxes are
not a status signal; deliverables and merge commits are. Hand wide exploratory
searches to a subagent so raw output stays out of the main context.

Both agents enforce these habits with one hook, `.claude/hooks/guardrails.py`,
wired for Codex in `.codex/hooks.json` (with the same session-status
`SessionStart` hook). It denies `grep -r` from the repo root, worktree writes
from the main tree, protected-branch deletion, closed-pre-registration backtest
knobs, a re-run or full-universe dry run of a screened idea
(`_rule_screen_rerun`) and malformed spec/plan names, and warns on bare
`pytest`, `cat` of the big docs, and edits to Claude setup (the mirror
reminder). Codex runs a new or changed hook only after it is trusted in
`/hooks`: until a guardrail change is reviewed there, follow its rules by hand.
A deny is final: never route around it with another tool.

## Commands

```bash
python scripts/dev/testrun.py <mode>  # full, fast, changed, file, suite: next section
python -m pytest tests/test_foo.py::test_bar -v  # single test, raw pytest
make check  # py_compile pass (Windows: python -m py_compile)
python scripts/data/fetch_backtest_data.py  # populate the CSV cache (once, network); every backtest/grid needs it
python scripts/backtest/run_backtest_range.py --train|--validation [--exit-model v2 --scale-out] [--strategy "RSI"] [--json out.json]
python scripts/backtest/tune_strategy.py --strategy "RSI" --grid key=v1,v2 --exit-model v2 --scale-out  # TRAIN-only grid
python scripts/reports/shadow_parity_report.py  # v2-vs-legacy comparison from data/shadow_plans.jsonl
python scripts/reports/regime_parity.py  # v239: stored market_regime_days vs a cache replay (boundary days reported, not failed)
python scripts/research/regime_base_rates.py  # v244: SPY base rates, bear-regime rules (DESCRIPTION; refuses a changed cache, checkpointed per year)
python scripts/reports/regime_shadow_report.py  # v244: N/WR/ExpR per stamped regime_action, closed main ledger (monitoring, never a screen)
make up / make logs / make restart  # docker compose lifecycle
```

## Testing and long-running work

Use `python scripts/dev/testrun.py <mode>` (one-line verdict), not raw pytest;
never re-run the full suite to check a local change:

- `changed` runs only the tests reaching your diff and widens to full whenever
  it cannot be sure (registry dispatch, an unplaceable file type, a failed git
  call). Inner loop only, not a gate. `--dry-run` prints the selection;
  `--audit` runs it then the full suite and reports misses (exit 1 on a miss;
  SKIPPED when it already widened; UNKNOWN, exit 2, if full did not complete).
- `file tests/test_foo.py` (~7s) while iterating; `fast` (~27s, skips the slow
  tier) for broader checks.
- `suite <name>` runs one feature's suite; `suites` lists them.
- `full` is CI's job, as is a bare `npm test`; frontend: `npm test -- --include
  <spec>` per task. A full run to chase an observed failure is debugging, not a
  plan step.

**Tests live in suites** (`tests/suites.toml`). A new `tests/` directory joins
exactly one suite in the same commit; a suite past `max_tests` is split by
feature, never the limit raised. CI builds one job per suite from that file;
never hand-list one in `deploy.yml` (`tests/dev/test_suites.py` enforces).
Detail: `docs/claude/testing-cost.md` § Test suites.

**Write tests that don't duplicate** (v268): parametrize first; a behaviour
shared by several implementations goes in a contract helper
(`tests/_contracts/`, `frontend/src/testing/`); never merge `invariant` or
`[protected]` tests. Detail: `testing-cost.md` § Writing tests that don't duplicate.

**A failed test is fixed and re-run alone** (`testrun.py file ...` or
`pytest path::test`), never by re-running the whole suite; a fix touching other
files widens to `testrun.py changed`. **No full suite before or after merging
to `main`**: CI runs it.
Every feature, fix or change updates the unit tests it affects and adds new ones
for what is new, in the same work (backend and frontend, edge and empty cases),
run green before you call it done. A test made obsolete, or a feature no longer used, is handled in the same work: delete or rewrite its tests, never leave them skipped, xfailed or silently dead. The partner never has to ask.

**Green means `0 failed` and `0 xfailed`.** A changed pass count is not itself a
failure. Timings swing 2-4x with machine load; do not re-measure to justify
a change. Backtests and grids run minutes to hours; chunk
them per strategy, no casual broad sweeps. Any script past a couple of minutes
prints flushed per-unit progress; past 15 minutes, a percent-complete figure
rewritten each unit (never summed by the reader) in a log deleted on completion.

Use at most one subagent at a time by default: dispatch, wait for its result,
then decide on another. Parallel subagents need the partner's explicit request;
a plan's parallelisation section only describes what could run concurrently. The
project Codex config enforces this one-agent limit.

Route work to Claude's role agents, mirrored in `.codex/agents/`, to keep bulk
output out of your context:
`test-runner` (full or fast suite), `backtest-runner` (runs past ~2 minutes),
`prod-inspector` (read-only VM questions), `symbol-verifier` (named symbols
exist), `task-implementer` then `task-reviewer` (one plan task each: `task_handoff.py <plan> <id>` writes the handoff; `agent_cost.py` checks cost),
`plan-briefer` (a spec's code context into
`.superpowers/briefs/<plan base>.md` first), `plan-writer` (specs and plans are written at the `opus` tier only; a plan from a
spec and that brief: `mode=index` (index and task ledger) first,
then, per part, `context_pack.py part <index> <N>` and one `mode=part <N>` given
that pack and the index (no pack: spec, index and brief, and log `CTX-FALLBACK
<plan> <N>: <reason>`), one at a time here, each appending task by
task to disk; at most 2 plans in progress per session; a plan cut off
mid-write resumes from its first missing task, never skipped or restarted. The
SessionStart hook prints `PLAN WIP` for such a plan: resume it before new work.
Record partner decisions in the index's `## Handoff` as made; commit the index,
each part and partials (`docs(vN): plan WIP`) as you go -- progress lives in the
repo, never in session memory;
`python scripts/dev/plan_lint.py <index>` must print PASS before the plan is
committed as finished), and
`expert-reviewer` (one expert role's read-only review, `role=<name>`, cited
`BLOCKING`/`ADVISORY` findings or `CLEAN`; dispatched by `panel` one role at a
time). Dispatch `task-implementer` at the plan task's `**Model:**` tier. When
`task-reviewer` (always sonnet) keeps blocking, climb the ladder in
`docs/claude/model-routing.md`: the same implementer once, then a fresh one a
tier up with the findings, then the main session implements the task; log
each step in `.superpowers/sdd/progress.md`.

## Function complexity limit

Every function and method you write or change ends at cyclomatic complexity
**below 15**: `python scripts/dev/complexity_gate.py` enforces it against
`scripts/dev/complexity_baseline.json` (`testrun.py full`, CI), failing on new,
risen, improved, gone; `--update` (only shrinks) in the same commit for the last
two. Closures count alone. Covers `swingbot/`, `scripts/`, `tests/`, entry
points; urgent fixes too.

- Split at a real seam (gather, decide, render), table-drive an `if/elif` chain,
  use guard clauses, name conditions as helpers. Ten-parameter helpers, giant
  comprehensions and `# noqa` do not count.
- A legacy function at 15 or more never gets worse: put new logic in a helper.
  Decomposing it is its own commit.
- A refactor never changes behaviour: tests first (charts: compare bytes), commit
  it apart from behaviour changes, route anything that could move a backtest
  number through `backtest-gate`. An older plan task loses to this rule.

Detail: `docs/claude/code-complexity.md`.

## Concurrent sessions and stale checkouts

Other sessions share this working tree and commit at any time; Claude
worktrees live under `.claude/worktrees/`.

- Before any status claim or commit, run `git fetch origin && git status -sb`
  (or `git rev-list --left-right --count main...origin/main`). A checkout that is
  behind describes the wrong project; a branch 0 ahead / N behind cannot be
  "published" by force (the push only deletes).
- Before committing, run `git log --oneline -5` and `git status --porcelain --
  <your paths>`; empty status on files you never committed means someone else
  did. Stage files by name, never `git add -A` or `git commit -a`, and commit
  finished units promptly.
- Never merge a branch another session may be working in without checking
  `git worktree list` and its recent commits.

## Specs, plans and versioning

Use `docs/superpowers/{specs,plans}/YYYY-MM-DD-vN-<name>.md`, numbered at
creation from one repo-wide counter over both document filenames and git log,
recomputed immediately before the commit (sessions race it). A plan created from
an existing spec reuses that spec's number. Document numbers and `VERSION.json`
release versions are independent (`document-conventions.md`).

Plans v146 and above stamp `**Model:** <haiku|sonnet|opus> — <reason>` first under
every `### Task`, per `docs/claude/model-routing.md`
(`tests/hooks/test_plan_model_stamp.py` enforces; v145 and earlier exempt).
Above v258 the index also carries `## Context refs` (grammar:
`document-conventions.md`); lint it once with `--resolve-refs` when written.

Never hard-code a `ui`/`bot` version in a plan, and give it no `Version:` line.
`Bump:` states the level only: `bot patch`, `ui minor`, `none`. Numbers resolve
at close-out from the then-current `VERSION.json`.

**Versioning is two independent lines, `ui` and `bot`; the test for a bump is an
observable difference, not diff size.** No bump for documentation, tests, CI, or
deploy plumbing (`working-conventions.md` lists the cases). A bump is its own
commit, made last once green: `release(bot): 1.2.0 -- summary`, with the matching
`ui_updated` / `bot_updated` stamp (UTC, `YYYY-MM-DD HH-MM-SS`). **Then** run
`python scripts/dev/build_version_matrix.py` and commit
`swingbot/admin/version_history.json` in a second commit repeating the release
summary and version (regenerating earlier records a `"working tree"` placeholder). A green run before the bump misses a missing regeneration:
re-run `testrun.py file tests/scripts/test_build_version_matrix.py` after bumping.

No plan file may exceed 1500 lines. Split it into more `_N` parts (lettered
`_2a`/`_2b`), never compress a task or split one across files; confirm the
`^### Task` sequence has no gap. From v197 a task is ≤ 20 KB
(split: `<id>`/`<id>b`), a plan may have any number of tasks. A plan never runs the full suite; CI does: after pushing, watch
(`gh run watch`) and fix failures alone. Per task: one narrow test file.
Detail: `document-conventions.md`.

"Implement plan vN" with nothing more means: in a worktree. Reuse the plan's
existing `.claude/worktrees/` worktree, else create it; `main` only when told so.

Standing permission: once every task of a plan is merged, run `close-out`
yourself, no waiting for the partner. A plan that changes anything a skill or
agent cites (path, symbol, rule, command, trap) aligns that skill first
(`close-out` Step 5b; `document-lifecycle.md`).

A diff touching a guide chapter's `sources:` (`docs/guide/`) updates that chapter
and its `reviewed_for`, or records `guide: no reader-visible change` in the
close-out commit; `python scripts/dev/guide_sources.py <base>..<head>` lists them.

A plan's `**Goal:**` is a paragraph block, not one sentence: why, what
changes, how, what stays, how success is measured
(`docs/claude/document-conventions.md`).

Write specs and plans directly on `main` and commit them once finished: no
branch, worktree or approval gate; branch or worktree only to implement. When
work stops being live, move its plan and spec in the closing commit:
`implemented/` for completed, abandoned or rolled-back work, `no-lift/` for
deliberately unmerged work that showed no edge (`document-lifecycle.md`). A doc
in a program folder (all eToro docs live in `etoro-migration/`) closes into that
folder's own `implemented/` or `no-lift/`.

## Git safety

Never delete, force-push or prune a branch whose name contains `backup`; ask the
user. Give `stable-*` branches the same rollback-point protection: create both a
branch and a tag at the same commit and push both by full refspec, and check
`git show-ref` and `git ls-remote origin` before trusting one. Before any other
branch deletion run `git rev-list --count main..<branch>` and stop if it is
non-zero; "merged" is the wrong test for deletable. Only a topic branch or
worktree you created for the current task is safe to clean up unasked. Never use
destructive git commands unless the user clearly authorized the exact action.

## Completion standard

For v74-style parameter searches use `config.searchable_attrs()` only.
`ScanParams` is frozen and picklable for process-pool safety; replay blind spots
must be recorded in the observability test, never hidden by a grid change. Live
scan and replay gating differ through OPEX and manual-scan behaviour; do not
unify them without a separate behaviour-change decision.

Keep changes focused, preserving module seams and style. Verify and report the
command and result. After edits, end with the file summary your global Codex
instructions require.
