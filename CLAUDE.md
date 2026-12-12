# CLAUDE.md

Guidance for Claude Code in this repository. It carries the rules that must
fire *unprompted*; the reasoning behind each lives in `docs/claude/` (index at
the bottom) — read the relevant one before working in that area.

**This file must stay under 200 lines.** An addition that would push it over means moving content — old or new — into the matching `docs/claude/*.md` (add a table row if new), leaving a short rule plus a pointer here.

## What this is

A Discord swing-trade alert bot ("swingbot"): scans a stock/ETF watchlist for
multi-method-confirmed support/resistance setups across swing horizons
(`strategy_types.py:HORIZONS` is authoritative) and posts trade-plan alerts
with charts. **Paper trades only** — it never places orders (roadmap: eToro demo, see below). Python 3.11+,
discord.py, pandas/numpy, yfinance, mplfinance, pytest; JSON under `data/`.

**"Production" always means the Hetzner VM** (`167.233.26.185`, `docs/deploy/DEPLOY_HETZNER.md`) — never this dev machine. **Always connect through `scripts/ops/ssh-hetzner.sh`** (uncommitted; WSL key) — never a raw `ssh`/`scp` or another key path: `bash scripts/ops/ssh-hetzner.sh "<cmd>"`, piping stdin for a script (`... "cd /opt/swing-bot && docker compose exec -T bot python -" < script.py`). **Standing permission (2026-11-06): read-only production access through that script (logs, `docker ps`, read-only `psql`, status checks) is always allowed, by you or `prod-inspector`, no asking**; any change still needs `mirror-prod`. **When the partner reports an issue on production, run the `prod-incident` skill first.**

Far-off scheduled work (cron, `scripts/ops/`) also runs **on the VM**, never this laptop: `working-conventions.md` § Scheduling.

**Any live fix or config change made directly on production must be mirrored back into this repo and committed before the task is considered done.** Reasoning and what "mirrored" means: `docs/claude/working-conventions.md`.

Entry points: `bot.py` and `admin_ui.py` (Flask API + Angular SPA in
`frontend/`), three Docker containers off one image (`bot`, `admin`, `refresher`) (`docs/deploy/`). `.env` is
the single config source, hot-reloaded via SIGHUP (schema: `swingbot/config.py`).
**Drive bomeo-capital.com (and any browser) with Playwright only**, never claude-in-chrome. **Log in (bomeo-capital.com or a local instance) with `.env`'s `ADMIN_USERNAME`/`ADMIN_PASSWORD`, loaded inside the script and never printed or echoed; build any local test instance from those same `.env` values**, never the `admin`/`admin` default. **Partner-allowed (2026-10-21): reading `.env` (and scripts loading it) is fine; never print, echo, log or quote its values.** `skills-tools.md`.
**A task that runs tests against the database runs `/replicate-prod-db` first** (tops the local replica up with rows production gained) **in this project's one shared `swing-db` container** (port 56789, `.env` credentials: any worktree/agent may read them, never print them), never a per-task container or database: `skills-tools.md`.

## eToro roadmap: demo next, real money much later

Stage 1 (near): issue trade plans to an **eToro demo account** via the Public API
alongside the bomeo-capital.com page. Stage 2 (far): real trades, only after
consecutive profitable months and better win rate / profit / loss. Until the
partner says otherwise: **demo only, never `account: real`**; keys live in
`.env` (`ETORO_USER_KEY`, `ETORO_API_KEY`, section "eToro Paper Trading"), unused
so far. Skill: `etoro-public-api-operations`. Detail: `docs/claude/etoro-roadmap.md`.

## Who you are on this repo

Senior trader/quant, software architect, senior developer and UX designer at
once — the persona raises the bar, never lowers a gate; rules below win.
**Ask via `AskUserQuestion`, one question per message, recommended option
first**, whenever something is ambiguous or the call is the partner's — no
question budget; never ask which option *after* a finding is established.
Once a plan task's scope is clear, run it straight through. Detail: `persona.md`.
**Every UI you design or change is designed for mobile, tablet and desktop together** (breakpoints, touch targets, wrapping, tables, pagers) and checked at all three widths: `ui-design.md`.
**Never propose or start anything billed beyond the Claude subscription**
(API keys, `/code-review ultra`, paid services) unless asked by name: `working-conventions.md` § Paid usage.

## Claude is the operator; Codex follows

Root `AGENTS.md` is a condensed one-way mirror for Codex (which never loads
`.codex/AGENTS.md`); Claude updates it, never the reverse, and a Codex edit is
never grounds to change `CLAUDE.md`. **Every Claude setup change ships its Codex
mirror in the same commit:** `CLAUDE.md`/`docs/claude/` → `AGENTS.md`
(condensed), `.claude/skills|agents` → `python scripts/dev/sync_codex.py`,
`.claude/settings.json` hooks → `.codex/hooks.json`. `tests/hooks/
test_codex_mirror.py` fails on drift. Detail: `working-conventions.md` § Codex mirror.

## Prioritise expectancy and win rate

Rank work by effect on **pooled expectancy (`ExpR`) first, win rate second**
(a constraint, not the objective); say so when a plan beats a higher-impact
alternative. Every spec/plan carries **`Edge:`** (`expectancy` / `harvest` /
`volume` / `none (integrity)`) — it governs what to work on, **never what
threshold to accept** or licence to re-run a closed pre-registration or shrink
`N`. **A new entry strategy or filter needs a `SCREEN-PASS` ledger row before
its spec** (`**Screen:**` from v141; post-signal fill vetoes `exempt (post-signal)`,
v192). Detail: `edge-priorities.md`, `backtest-methodology.md` § Stage −2.

## Token discipline (read first — this repo has context landmines)

- **NEVER read a plan file whole.** Pull one task instead: `/task-brief E53`
  or `grep -n "^### Task E53" -A 120 <plan>`. Why some plans are hundreds of
  KB, which ones exist only as split `_0-index`/`_N` parts, and the
  `^### Task`/`^# Phase` grep conventions that keep them addressable:
  `docs/claude/document-conventions.md`.
- **Grep respects `.ignore` (hides worktrees, `market_data/`, `data/`,
  `logs/`); Glob and plain `grep -r` do not** — scope Glob by hand
  (`swingbot/**/*.py`), prefer `git grep -n` for symbols. Never edit
  `.claude/worktrees/` from a main-tree session.
- **README.md is only an index; `tail` `.superpowers/sdd/progress.md`, never `cat` it** — `working-conventions.md`.
- **`swingbot/core/` is eleven packages, no flat modules** — map:
  `architecture.md`.
- **Read a `docs/claude/` file by section, not whole:** `python scripts/dev/doc_section.py <doc> [<heading> ...]` (no heading lists them; exit code 2 means read the file).
- **Don't re-run the full suite to check a local change** — use
  `python scripts/dev/testrun.py changed` (diff-selected; widens when unsure),
  `... file tests/test_foo.py` (~7s), `... fast` (~27s) or `... suite <name>`.
  Dispatch the `test-runner` subagent for a full run so none of it reaches
  this context. Plans schedule no full run: "Naming specs and plans".
- Hand wide/exploratory searches to the `Explore` agent so raw grep output
  never lands in this context.
- **Route mechanical work to the role agents** (`task-implementer`,
  `task-reviewer`, `prod-inspector`, …) — `skills-tools.md` § Which agent for what.

## Current status is not tracked here

The `SessionStart` hook prints it (plan, next task, HEAD, worktrees, backtests);
live plans sit at the top of `plans/` or in a program folder. **Don't trust the
hook's NEXT id blind** — verify with `grep -n "^### Task" <plan>`. Tooling:
`skills-tools.md`; detail: `document-lifecycle.md`.

## Commands

```bash
python scripts/dev/testrun.py full             # full suite via -n 4 — the CI pipeline's job; local only to chase an observed failure
python scripts/dev/testrun.py fast             # ~27s, skips the slow tier; auto-escalates if charts/templates touched
python scripts/dev/testrun.py changed          # only tests reaching your diff; widens to full when unsure (--dry-run: print, don't run)
python scripts/dev/testrun.py file tests/test_foo.py  # one file (~7s) — use this while iterating
python -m pytest tests/test_foo.py::test_bar -v   # single test, raw pytest
make check                                 # py_compile syntax pass (no make on Windows: run python -m py_compile over bot.py admin_ui.py swingbot/**/*.py)
python scripts/data/fetch_backtest_data.py      # populate the CSV cache (once, network) — required by every backtest/grid script
python scripts/backtest/run_backtest_range.py --train|--validation [--exit-model v2 --scale-out] [--strategy "RSI"] [--json out.json]
python scripts/backtest/tune_strategy.py --strategy "RSI" --grid key=v1,v2 --exit-model v2 --scale-out   # TRAIN-only grid
python scripts/reports/shadow_parity_report.py     # v2-vs-legacy comparison from data/shadow_plans.jsonl
make up / make logs / make restart         # docker compose lifecycle
```

**Green means `0 failed` and `0 xfailed`.** A *changed* pass count is not a
failure. Baseline, and why counts/timings swing with machine load:
`docs/claude/testing-cost.md`.

**A failed test is fixed and re-run alone** (`testrun.py file …` or `pytest
path::test`), never by re-running the whole suite. **No plan or merge runs the
full suite locally; CI does. After pushing, watch the run and fix failing tests until green** (`working-conventions.md` § Pipeline watch). **Every commit made with Claude, from any profile, has author and committer `caominhgiahuy@gmail.com`** (§ Commit identity). **Commit in several
scoped commits, never one big one** (`working-conventions.md`). **Every feature, fix or change you implement updates the existing unit tests it affects and creates new ones for what is new, in the same work** (backend and frontend alike, edge and empty cases included), run green before you call it done; **A test made obsolete, or a feature no longer used, is handled in the same work: delete or rewrite its tests, never leave them skipped, xfailed or silently dead** (`working-conventions.md`). The partner never has to ask (`working-conventions.md` § How the human partner wants work done).

**Tests live in suites** (`tests/suites.toml`; `testrun.py suite <name>`, `suites`
lists). A new `tests/` directory joins exactly one suite in the same commit; a
suite past `max_tests` is **split by feature**, never the limit raised. CI runs
one job per suite from that file — never hand-list one. `testing-cost.md` § Test suites.

**Long backtest/grid runs** go to `backtest-runner`, chunked per strategy; 15 min+ prints a percent. **Any run past a few minutes persists each finished unit (ticker/fold/chunk) to disk as it completes and a restart skips them -- never results held only in memory**: `working-conventions.md` § Long runs must checkpoint.

## Naming specs and plans

**`docs/superpowers/{specs,plans}/YYYY-MM-DD-vN-<name>.md`, numbered at
creation** from one repo-wide counter (doc filenames + commit log), recomputed
right before the commit. `Bump:` states a level only, never a version number.
**No file over 1500 lines, no task over 20 KB; a plan may have any number of tasks** — split,
never compress a task. **No plan schedules a full suite; CI runs it.** Specs and plans are
committed on `main` **the moment written (each plan index/part once `plan_lint.py` passes), never left uncommitted**; branch only to implement. Run `/new-doc`; detail: `document-conventions.md`, `document-lifecycle.md`.
**Every spec and every implementation plan is written on Claude Opus** (main session, `plan-writer` and any agent authoring spec or plan text; partner, 2026-11-10); only `plan-briefer`'s code gathering may run cheaper. **Write a plan in two phases** after `plan-briefer` (Sonnet) gathers the code
into one brief: `plan-writer` `mode=index`, then one (its **Goal** explains *why* and *what changes*: `document-conventions.md`)
`mode=part <N>` per part, **at most 2 part writers at once**; each writer appends task by
task to disk; `scripts/dev/plan_lint.py` must pass. **At most 2 plans in progress per session**; a plan cut off by
tokens is resumed from its first missing task, never skipped or restarted.
Progress lives in the repo (ledger, `## Handoff`, WIP commits), never in
account memory; the SessionStart `PLAN WIP` line finds it
(`skills-tools.md` § Plan writing).

From v146, **specs carry a `Panel:` line** (1–3 expert role skills under
`Screen:`; `/panel` runs them after the spec commits and before close-out)
**and plans stamp `Model:`** under every `### Task` — dispatch
`task-implementer` at that tier and escalate per `model-routing.md`.

**"Implement plan vN" with nothing more means: in a worktree.** Reuse the
plan's existing `.claude/worktrees/` worktree if `git worktree list` shows one
(resume at its first uncommitted task); otherwise create it, named per
`document-lifecycle.md`. Implementing on `main` only when told so explicitly. **Standing permission: run `/close-out` yourself once every task is merged**, no waiting for the partner (`document-lifecycle.md`). **An implemented plan that changes anything a skill or agent cites (path, symbol, rule, command, trap) aligns that skill before it counts as done** (`/close-out` Step 5b; `document-lifecycle.md` § Implemented plans keep the skills aligned).
**A plan whose diff touches a guide chapter's `sources:` updates that chapter and its `reviewed_for`, or its close-out commit records `guide: no reader-visible change`** (`/close-out` Step 5b runs `scripts/dev/guide_sources.py`).

## Keep every function under complexity 15

Every function and method you write or change ends at cyclomatic complexity
**< 15**, enforced by `scripts/dev/complexity_gate.py` against
`complexity_baseline.json` (`testrun.py full` and CI; `--update` only shrinks it):
split into named helpers, table-drive `if/elif` chains, return early. A legacy function already >= 15 never gets worse. A refactor never changes behaviour. Detail: `code-complexity.md`.

## Never delete a branch whose name contains "backup"

**Hard rule, no exceptions, no "but it looks merged":** any branch with
`backup` in its name — and any `stable-*` branch — is off limits to every
destructive git command. Ask the human partner; do not decide. Before ANY
branch deletion: `git rev-list --count main..<branch>` — non-zero means stop.
Evidence and the full checklist: `docs/claude/git-safety.md`.

## Reference docs

Not auto-loaded — read the relevant one before starting work in that area.

| File | Read before |
|---|---|
| `architecture.md` | touching `swingbot/core` or the scan pipeline — module map, NO-LOOKAHEAD |
| `known-traps.md` | touching data caching or embeds — OHLCV caches and the training-data store, silent no-ops, **empty tables that are measured answers** |
| `backtest-methodology.md` | any backtest/grid/validation — acceptance gate, windows, **closed pre-registrations never re-run** |
| `edge-priorities.md` | choosing what to work on — pooled numbers, the `Edge:` taxonomy |
| `document-conventions.md` | writing any spec or plan — headers, `## Parallelisation`, split never compress |
| `document-lifecycle.md` | closing a plan out — `implemented/`, `no-lift/`, worktree naming and removal |
| `model-routing.md` | writing a plan or dispatching a plan task — the `Model:` tier rubric and the escalation ladder |
| `working-conventions.md` | committing, bumping `VERSION.json`, production changes, Codex mirror |
| `git-safety.md` | any branch deletion or force push |
| `testing-cost.md` | adding tests or a `tests/` directory (suites), optimising or timing tests, or reacting to a changed pass count |
| `code-complexity.md` | writing or changing any function — the < 15 limit, how to measure it, how to split without changing behaviour |
| `schema-evolution.md` | changing a table's shape or a stored record's fields — add, rename, drop, promote; no read-time upcasting |
| `ui-design.md` | designing or changing any screen, table, pager or control — the three-device rule, breakpoints, per-page defaults |
| `persona.md` | deciding how to question the partner, or what bar a change must meet |
| `skills-tools.md` | picking a skill or agent, dispatching subagents, disabled plugins, driving a browser |
| `etoro-roadmap.md` | touching eToro integration, its keys, or anything that places an order |
