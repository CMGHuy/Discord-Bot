# Working conventions

Referenced from the root `CLAUDE.md`.

**Spec and plan authoring — filenames, the `vN` counter, header blocks, length
budgets, parallelisation, `implemented/` — lives in `document-conventions.md`.**
This file is session hygiene: commits, shared state, and versioning.

- **Always split a change into several scoped commits, never one big one**
  (fix + its test; backend vs frontend; docs vs code; CI vs tooling). Stage by
  path per group, one message per group. A diff touching unrelated areas is a
  sign to split, not to summarise.
- Conventional commits (`feat:`, `fix:`, `test:`, `docs:`, `refactor:`), one
  commit per task; the task's own narrow test run
  (`scripts/dev/testrun.py file ...`, or `fast` when it crosses files) plus
  `make check` green before each. **No plan runs the full suite** — the CI
  pipeline does, on push to `main`. See `document-conventions.md` -> "No full
  suite in a plan" and § Pipeline watch below.
- Active plans live in `docs/superpowers/plans/*.md` with a Progress block at
  the top; the per-task execution ledger is `.superpowers/sdd/progress.md`
  (gitignored). Update both when completing plan tasks — both have drifted
  before (tasks marked done that weren't), so verify against `git log` and
  actual files before trusting either.
- **README.md is only an index** — read the one topic file it points at
  rather than the README itself. `tail` `.superpowers/sdd/progress.md`, never
  `cat` it: it grows with every plan run (moved here from `CLAUDE.md`, v235).
- **Concurrent Claude sessions share this working tree.** Stage specific files,
  never `git add -A`; commit generated artifacts (especially the registry)
  immediately — uncommitted generated state has been silently wiped by another
  session's git operations before.
- Live git worktrees under `.claude/worktrees/` are full repo copies. Check
  `git worktree list` before assuming a stray path is dead. Never edit files
  there from a main-tree session — you will be editing a different branch.

## Commit identity

**Every commit on this repo made with Claude has `caominhgiahuy@gmail.com` as
both author and committer** (partner, 2026-12-05). It applies to every profile
(`claude`, `claude-bo`, `claude-meo`), every subagent and worktree, and Codex.

- The repo's `.git/config` sets it, and worktrees inherit it. The global git
  config holds a different address, so check `git config user.email` before the
  first commit in a new clone; if it differs, run
  `git config user.email caominhgiahuy@gmail.com` (repo-local, never `--global`).
- Never override it with `--author`, `-c user.email=...` or the
  `GIT_AUTHOR_EMAIL` / `GIT_COMMITTER_EMAIL` variables.
- `Co-Authored-By:` trailers are not the author and stay as they are.
- History was rewritten to this address on 2026-12-05. Never merge or push from
  a clone made before then: it brings the old history back.

## Versioning: when to bump `VERSION.json`

`VERSION.json` carries **two independent version lines**, `ui` and `bot`, and
the admin sidebar renders both. They move separately — `bot` sat at `1.1.2`
through five consecutive `ui` releases. **Bump only the line you changed**;
bump both only when the change genuinely lands in both.

The test is **not how large the diff is**. It is whether the thing the number
names became different *for whoever uses it*. This repo already contains the
pair that makes the distinction concrete:

| Release | What it did | Bump |
|---|---|---|
| **A** (`8ad637c`) | Flipped the default so the SPA became the admin UI | ui 1.0.9 → **1.1.0** (minor) |
| **B** (`8bfd050`) | Deleted the whole Jinja UI — 20 templates, `pages.py`, 10 test files | ui 1.2.1 → **1.2.2** (patch) |

Release B is by far the bigger diff and by far the smaller bump. It removed a
UI nobody was being served any more, so nobody's experience changed. Release A
changed one flag and every user got a different product. **Observable
difference is the question; size of change is not.**

A spec predicts its own bump on a `Bump:` header line before the work starts —
see `document-conventions.md`, "The header block".

### The three levels

**Patch — `x.y.Z`.** The default, and what nearly every release has been.
Anything that ships and that someone might notice: a new control, a bug fix, a
tuning change, a visual adjustment. Also the correct bump for a large internal
refactor or deletion with no outward effect.

**Minor — `x.Y.0`.** The component is materially different to the person using
it. Three in this repo's life, and they are the entire set:

- `ui 1.1.0` — Release A, the SPA becomes the admin UI.
- `ui 1.2.0` — the SPA refresh (plan v21): every workspace rebuilt.
- `bot 1.1.0` (`9b979be`) — Plan Engine v2: how trade plans are produced changed.

The shape of a minor is that someone who used this yesterday has to look at it
anew. An Angular migration is the canonical example.

**Major — `X.0.0`.** Never used. Reserved for a release that *breaks an
existing install* rather than improving it: `data/*.json` needing migration
before the bot will start, `.env` keys removed rather than added, or paper-trade
history becoming incomparable to what came before. If a deploy needs a manual
step on the server, or a one-way migration, it is major. Do not spend it on
"this is a big feature" — that is what minor is for.

### Each part is an integer, not a digit

`1.0.9` is followed by `1.0.10`, not by `1.1.0`. There is no carry and no
ceiling — `1.1.1000` is a perfectly legal version. A part rolls over **only**
when the rule above says the bump is a minor or a major, never because the
number next to it "ran out".

This is not hypothetical: `bot` ran `1.0.9 → 1.0.10 → … → 1.0.15` before
Plan Engine v2 took it to `1.1.0`, and that minor was earned by the engine
change, not by the counter. Reading `1.0.9` as "nearly 1.1" would have bumped
a minor for eleven patches in a row.

### When NOT to bump

Most commits. There have been roughly 20 bumps across the repo's whole life
against hundreds of commits. Do not bump for documentation, tests, CI or deploy
plumbing, comments, plans and specs, or anything that cannot change what a
running container does. `0379574` (a 600-line cleanup) and `ab7fe4c` (the deploy
path fix) correctly bumped nothing: neither alters what the bot or the admin
*does*.

### How

A bump is **its own commit**, in the established format — and it goes **last**,
after the work it names is committed and green, so the version commit is a
release marker rather than a guess about what will land:

```
release(ui): 1.2.0 -- the SPA refresh
release(bot): 1.1.0 -- plan engine v2
```

Set the matching `ui_updated` / `bot_updated` stamp alongside it
(`YYYY-MM-DD HH-MM-SS`, UTC).

**Then run `python scripts/dev/build_version_matrix.py` and commit
`swingbot/admin/version_history.json`.** This is not optional and it is not
cosmetic: `test_the_committed_file_matches_the_current_generator` asserts the
frozen file's `current` pair equals `VERSION.json`, so a bump without a
regeneration is a red suite. This paragraph used to read "touching only
`VERSION.json`", and following it exactly is what produced that failure at
`123d244`.

**The local gate cannot catch this one, structurally.** The rule above says the
bump goes last, *after* green — so the suite you ran was green against the old
version and the mismatch only exists afterwards. Either re-run
`python scripts/dev/testrun.py file tests/scripts/test_build_version_matrix.py`
after bumping (1s), or treat the regeneration as part of the bump rather than
as a follow-up. Do not conclude from a green pre-bump run that the release
commit is safe.

Regenerating also wants the bump **already committed**: the generator walks
`git log` for `VERSION.json` and records the working tree's uncommitted value
as `"commit": "uncommitted", "subject": "working tree"`. Release 1.3.0 committed
exactly that placeholder as its own newest pair, and it stayed there until the
next release regenerated over it. Order is: bump commit, then regenerate, then
commit the artifact.

**The regeneration commit's message is not boilerplate.** `chore(ui):
regenerate version_history.json for 1.7.6` on its own names the mechanical
step but not what shipped — a reader scanning `git log` for "what changed in
1.7.6" gets nothing from it. Carry the same summary the release commit above
it used, plus the version number, e.g.:

```
chore(ui): 1.7.6 -- Dashboard per-group columns, Hold, projected P&L/R
```

not

```
chore(ui): regenerate version_history.json for 1.7.6
```

The mechanical fact (this commit exists because the generator must run after
the bump commit, not before) is already explained above and does not need
restating in every commit message.

### What `last_updated` in the sidebar actually is

`get_versions()` also returns `last_updated` — `VERSION.json`'s own mtime — and
the sidebar shows it beside the numbers. It is **not** "when the version last
changed". Under the image-based deploy the file is copied into the image from a
fresh CI checkout, so its mtime is effectively *when the image was built*. That
is the useful reading and the one the UI wants, but do not mistake it for a
release date: it moves on every deploy, including deploys that bump nothing.

## Mirroring production changes back

**Any live fix or config change made directly on production must be mirrored
back into this repo and committed before the task is considered done** — a
`.env` edit, a `data/watchlist.json` trim, anything changed by hand over SSH
while debugging a live incident. Production's `.env`/`data/` are gitignored
and never deploy *from* this repo, so a change made only on the box is
invisible here, silently reverts on the next manual edit, and leaves the two
environments to drift apart.

Mirroring means: the equivalent local file updated (`.env.example`/docs for a
config value, the local `data/` mirror for a watchlist edit), and — if the
change reveals a real code bug rather than just a bad setting — an actual code
fix committed, not just the live workaround. Update `.env.example`'s own
default alongside any `.env` config value this reveals should change (e.g.
`DEFAULT_HISTORY_PERIOD`).

## Sharing the working tree with other sessions

Other sessions (Claude and Codex) work in this same main tree and commit on
their own schedule; `git add -A` or `git commit -a` from one sweeps up every
untracked and modified file in the tree, including another session's
half-written work.

- Before any status claim, audit or commit, `git fetch origin && git status -sb`
  (`git-safety.md`): a stale checkout describes the wrong project.
- Before committing, `git log --oneline -5` and `git status --porcelain --
  <your paths>`. An empty status on files you never committed means someone
  else already committed them; check `git show HEAD:<path>` is your final
  version rather than assuming your commit is the one that landed.
- **Stage files by name**, never `-A` or `-a`, and commit a finished unit
  promptly instead of leaving it uncommitted across a long background run.
- Do not edit source while a full-suite run is in flight: it reads the tree
  as it goes, and a half-written file fails tests that were never broken.

## Investigating production (read-only)

- **The real book lives on the VM, not here.** The `journal_entries`, `trades` and `plans` tables of a dev database are
  fixture data (tells: every entry bullish, `holding_days` of 0,
  `opened_at`/`closed_at` a fraction of a second apart). **Never derive a pooled figure — ExpR, win rate, N —
  from them.** The specs that did drew a wrong conclusion. Query the real
  tables with `scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose
  exec -T db psql -U swingbot -d swingbot -c '<read-only SQL>'"`, and when a
  document cites a book figure, check which table it came from.
- **Use the bind-mounted logs, not `docker logs`.** A deploy recreates the
  containers, so `docker logs` shows only minutes of history after any release
  and looks like "no errors" while a multi-day outage sits in the rotated
  files. The history is `/opt/swing-bot/logs/{bot,admin}.log*` (note the
  hyphen; rotated at ~5 MB). Split findings into *still firing in the current
  log* versus *historical*, and say which is which.
- Ssh is outward-facing: run it only when the task needs it, never to deploy
  or change anything without an explicit ask (`/deploy`, `mirror-prod`).

## How the human partner wants work done

- **A wrong premise gets recorded, not menu-ed.** State the correction with
  evidence, then write it into its durable home (`CLAUDE.md` for standing
  rules, `known-traps.md` for "looks broken but isn't", `backtest-methodology.md`
  for closed pre-registrations, the spec's own header for component status)
  and commit. Ask only when proceeding would be unsafe or irreversible.
- **Implementing anything includes its unit tests.** Whenever the partner
  asks for a feature, fix or change, write the unit tests for it in the same
  piece of work (pytest for Python, Vitest specs for the frontend), covering
  the happy path, the empty/`null` case and the boundaries, and fix any
  fixture a new field breaks. Run them green before reporting done. Say so
  plainly when a test cannot run here (e.g. the test database is down and the
  tests skip) rather than counting it as passing. The partner should never
  have to ask "add unit tests for it".
- **Obsolete tests and unused features are cleaned up in the same work.**
  When a change makes a test obsolete (behaviour removed or replaced, a
  duplicate, a test of a deleted symbol) or leaves a feature unused (dead
  code, a retired endpoint, flag or screen), handle its tests right then:
  delete a test that no longer protects anything, rewrite one whose intent
  still holds, and remove the dead code together with its tests. Never leave a
  test skipped, xfailed, commented out or asserting stale behaviour to get
  green. Before deleting, confirm the lines it covered are gone or covered
  elsewhere (the v268 coverage gate does this for bulk consolidation), and
  name each removed test in the plan's results (commits are one-line).
  The partner should never have to ask "remove the old tests".
- **Prove correctness, then move on.** Run the touched tests, confirm green,
  commit. Timings on this machine swing 2-4x with external load, so do not
  re-measure to justify a change; record an unverifiable timing claim as
  unverified (`testing-cost.md`).

## Long-running scripts must report progress

**Any script meant to run in the background for more than a couple of minutes
must print incremental progress** — one flushed line per unit of work
(fold/ticker/chunk), not just a final summary once everything is done.

`scripts/backtest/wf_run.py --full` is the counterexample that cost a whole monitoring
session: it only prints the fold table after `run_folds()` fully returns, so a
multi-hour run gives zero signal beyond OS-level CPU time until the very end.
When writing or invoking a new long-running script, either confirm it already
logs per-unit progress, or add a `print(..., flush=True)` (or `log.info`) per
completed unit before kicking it off — don't discover this gap hours into an
unmonitorable run.

**Past 15 minutes of expected runtime, per-unit prints are not enough on
their own — maintain a percent-complete progress log** alongside them: a
small plain-text file (scratchpad dir for an ad-hoc script; a subagent's own
report file — see below — when dispatched via `Agent`) holding a line like
`37/89 tickers (42%)`, rewritten at each unit of work so the current
percentage is always the last thing in the file, never a log the reader has
to total up by hand. Asked "how far along," read that file and answer with
the percentage it states, not a paraphrase of recent prints. **Delete the log
once the task finishes** (success or failure) — it exists only to answer that
one question while the task is live, not as a permanent artifact.

## Long runs must checkpoint (never hold results only in memory)

**A script that runs past a few minutes writes each finished unit of work
(ticker, fold, chunk) to disk the moment it completes, and a restart reads
those files and replays only the missing units.** A progress line says how far
a run got; only a checkpoint lets the next session pick it up. The
counterexample: the v191 arm K Stage -1 census held every ticker's rows in a
dict, died at 61/67 tickers after ~20 hours, and all 61 were lost -- a rerun of
the 6 missing tickers was impossible.

- **Location and format:** under git-ignored `logs/`, one JSON file per unit,
  written to a `.tmp` and `replace`d so a kill never leaves a half file; remove
  the directory when the run completes (like the percent log above).
- **Invalidate on change:** each checkpoint carries a fingerprint of everything
  the unit depends on (arm, window, grid and a hash of the code it replays). A
  mismatch is ignored and recomputed, never reused -- a stale checkpoint must
  not leak into frozen evidence.
- **The final artifact comes from one complete pass over all units**, merged in
  a fixed order, so a resumed run is byte-identical to an uninterrupted one.
- **Say it on resume:** print `resuming: n/N units restored` first, so the log
  shows the run did not start from scratch.
- **Before launching** any run expected past a few minutes, confirm the script
  checkpoints; if it does not, add it (with a test that kills mid-run and
  resumes) before the first run, not after the first crash. Reference
  implementation: `build()` in `scripts/backtest/measure_atr_band_stop.py`.

## Subagents must keep a progress file

**A subagent dispatched for multi-step or long-running work keeps a plain-text
progress file the controller can safely check** — in the
subagent-driven-development workflow, its own `task-N-report.md` under
`.superpowers/sdd/<plan>/` — updated at each real milestone, not written once as
a draft at the start and left stale until the final report.

The subagent's own tool-call transcript is off-limits for the controller to read
directly (it risks overflowing that context), so a report file touched only at
the start and at the very end leaves the controller with no way to tell "still
working" from "silently stalled" for hours.

This binds hardest when the subagent kicks off a background sweep or backtest of
its own and then waits on it: **update the file before waiting, not only after.**

Past 15 minutes of expected runtime this report must carry a percent-complete
figure (see "Long-running scripts must report progress" above), and gets
deleted once the subagent's final report lands — the controller answers a
mid-run progress question from this file's percentage, never by reading the
subagent's own transcript.

## Scheduling far-off work

Anything that must run well after the current session (the next trading day, a
week-long soak check) is scheduled **on the Hetzner VM**, not on the dev laptop
(`CronCreate`/`/loop`/`/schedule` sessions die when it sleeps or shuts down).

- Write the job as a script under `scripts/ops/` plus an idempotent
  `install_<name>_cron.sh`; pattern: `install_intraday_coverage_cron.sh`.
  One-shot jobs remove their own crontab line when they finish.
- Install it through `ssh-hetzner.sh` after the scripts have deployed (push to
  `main`), and commit the scripts — a cron only on the box is an unmirrored
  live change (§ Production changes).
- The job logs to `logs/<name>.log` on the VM. It is read-only checks only; work
  that needs Claude (suite, commits, moving a plan) is picked up by the next
  session, which reads that log first.
- Tell the partner when it will run and where the log is.
- **One recorded exception (v265, partner's call 2026-12-02):** the Windows
  scheduled task `SwingBot backup pull` (`scripts/ops/install_pull_task.ps1`,
  installed by the partner) runs `scripts/ops/pull_backups.sh` on this PC daily
  at 09:00, because a pull *to* the PC can only run on the PC. It runs only
  while the partner is logged on; its log is the main checkout's
  `backups/pull_task.log`, and the VM's backup watch flags it after 7 days
  without a verified pull (`DEPLOY_HETZNER.md`, "Scheduled pull (v265)").

## Codex mirror

Moved from the root `CLAUDE.md` verbatim by v107.

This repo also has a Codex agent (root `AGENTS.md` — Codex never loads
`.codex/AGENTS.md`), a condensed mirror of this file, not an independent
source. **Claude is the primary operator** — the one making decisions,
executing plans, owning these conventions. The sync is **one-way**: when a
change here or under `docs/claude/` should reach `AGENTS.md`, a Claude session
updates it, condensed, not copied. A Codex-authored edit is never grounds to
change `CLAUDE.md`/`docs/claude/*.md`; if the two disagree, fix `AGENTS.md`.

### Codex runs the same setup, and every change ships its mirror

Added 2026-09-28 at the partner's request: Codex follows the same conventions
and workflow as Claude, so **every change to the Claude setup updates Codex in
the same commit**, never as a follow-up. Codex 0.153 natively loads repo skills
(`.agents/skills/`), role agents (`.codex/agents/*.toml`) and hooks
(`.codex/hooks.json`, Claude-compatible `permissionDecision` protocol), so the
mirror is the real setup, not a prose summary of it:

| Claude (canonical) | Codex (mirror) | Sync |
|---|---|---|
| `CLAUDE.md`, `docs/claude/*.md` | `AGENTS.md` | by hand, condensed (32 KiB Codex cap) |
| `.claude/skills/<n>/SKILL.md` | `.agents/skills/<n>/SKILL.md` (+ `agents/openai.yaml` disabling implicit use for `disable-model-invocation` skills) | `python scripts/dev/sync_codex.py` |
| `.claude/agents/<n>.md` | `.codex/agents/<n>.toml` | `python scripts/dev/sync_codex.py` |
| `.claude/settings.json` hooks | `.codex/hooks.json` | by hand; `usage-watch.ps1` is Claude-only |
| `.claude/hooks/guardrails.py` | the same file (Codex runs it) | nothing to copy; its `apply_patch` rule is Codex's edit path |

Enforcement is layered so no single miss slips through:

- **At the edit:** `guardrails.py` warns on any write to a Claude setup path
  (both agents).
- **At the suite:** `tests/hooks/test_codex_mirror.py` runs `sync_codex.py
  --check`: generated copies byte-current, no orphans, `AGENTS.md` naming every
  skill, agent and `docs/claude/*.md`, and Codex's hooks running the same
  guardrail command.

The check proves *coverage*, not *meaning*: a changed rule inside
`docs/claude/` still needs a human-judged condensation into `AGENTS.md`. Never
hand-edit a generated file; a new Claude hook or a changed matcher needs a
matching `.codex/hooks.json` entry, and Codex runs it only after the partner
trusts it in `/hooks`.

## Paid usage

Added 2026-10-14 at the partner's request. The only cost allowed is the Claude
subscription. Never propose, start, schedule or script anything billed on top
of it unless the partner asks for it by name in that message: API-key LLM calls (`ANTHROPIC_API_KEY` etc.), `/code-review ultra` (billed), paid
data or hosting services, and `claude plugin eval` (a billed child `claude` run
per case). The per-skill `evals/` suites were deleted on 2026-11-11 at the
partner's request; never recreate them. A skill `description:` edit is checked
against its trigger table and `tests/hooks/test_role_skills.py` (free). Subagents
on the subscription (`Agent`, `/panel`) are not extra cost.

**Never offer it either** (partner, 2026-11-11): no billed option in an
`AskUserQuestion`, a closing summary or an "I can run X if you want" line, and
no `evals/` cases written for any skill — its trigger table and
`tests/hooks/` are the check.

## Permissions follow every worktree

`.claude/settings.local.json` is git-ignored, so a new worktree used to start
without the allow rules granted on the main checkout. The `SessionStart` hook
`.claude/hooks/sync-local-settings.py` copies it when missing and otherwise adds
the allow rules main has and the worktree lacks (never removes a worktree-only allow rule; deny/ask mirror main exactly, so lifting one lifts it everywhere);
`.worktreeinclude` covers worktrees Claude Code creates itself. Claude-only, so
it has no Codex mirror (like the usage watcher).

`.env` is readable (partner, 2026-11-04): no `.env` deny rules; allow rules cover the
main checkout's `.env` by absolute path so worktrees (which have none) can read it.
Values are still never printed, echoed or logged.

## Pipeline watch

After a merge to `main` is **pushed**, Claude follows the CI run until it ends —
the full suites run there (`.github/workflows/deploy.yml`), not locally.

1. `gh run list --branch main --limit 1 --json databaseId,status,conclusion`
   for the run id, then `gh run watch <id> --exit-status` in the background
   (`run_in_background`), so the wait costs no turns.
2. Green: report it and continue (close-out, deploy follows by itself).
3. Red: `gh run view <id> --log-failed > <scratchpad file>`, read only the
   failing test names and assertion lines, fix each (`testrun.py file ...`,
   alone, never the whole suite), commit scoped, push, and watch the new run.
   A load-sensitive timeout that passes alone is re-run in the pipeline
   (`gh run rerun <id> --failed`) and recorded, not "fixed".
4. A failure that is not a unit test (build, lint, complexity gate, deploy job)
   is read the same way; a deploy-job failure touches production, so stop and
   tell the partner rather than retry.

Never push to `main` and walk away: the plan is not closed out while the run is
red or pending.
