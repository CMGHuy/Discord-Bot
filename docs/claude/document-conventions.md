# Document conventions — specs and plans

Referenced from the root `CLAUDE.md`. **Read before writing any spec or plan.**

This file is only about *authoring* the documents. Closing one out — the
`implemented/` and `no-lift/` moves, worktree naming and removal — is
`document-lifecycle.md`. Session hygiene (commits, concurrent sessions) and the
`VERSION.json` rules are `working-conventions.md`.

## Naming

**`docs/superpowers/{specs,plans}/YYYY-MM-DD-vN-<document-name>.md` — every
new spec and plan is numbered at creation, before the first commit that
creates it:**

```
2026-08-25-v58-partial-plan-reframe-design.md   (spec, live, numbered from creation)
2026-07-14-v6-gatekeeper_0-index.md             (one document split into parts, still numbered as one)
```

**History.** This repo briefly ran a *deferred*-numbering scheme
(2026-08-24 – 2026-08-25): specs and plans stayed numberless while live, and
got their `vN` only at close-out, to avoid a number claimed up front
colliding with reordered execution or sitting unused as a permanent gap.
That reasoning was sound on its own terms, but it broke on a case it didn't
account for: `v56`/`v57` were spent as informal hotfix labels in commit-
message subjects (`fix(v56): ...`, `perf(v56): ...`, `fix(v57): ...`) with
no matching doc file at all — a scheme that only ever counted doc filenames
had no way to see those numbers were already gone, and a document numbered
at its own close-out under that scheme would have reissued one of them.
Reverted back to numbering at creation for that reason, with the counter now
reading two sources instead of one (below) so an informal commit-message
`vN` can't be silently reissued again.

**`vN` is one repo-wide counter that only ever increments.** Not
per-feature, not per-document-type: specs and plans draw from the same
sequence. Next number, computed from **both** doc filenames and git log —
recomputed immediately before the commit that creates the document, not
trusted from an earlier read:

```bash
{ find docs/superpowers/specs docs/superpowers/plans -name '*.md' | grep -oE 'v[0-9]+'
  git log --oneline --all | grep -oE '\(v[0-9]+\)' | grep -oE '[0-9]+' | sed 's/^/v/'
} | sort -V | tail -1
```

Use `find`, not `ls`, on the two directories — closed documents live one
level down in `implemented/`/`no-lift/`, and an `ls` that misses them
returns a stale maximum. The `git log` half exists specifically for the
`v56`/`v57` case above: a hotfix committed straight to `main` with a `vN`
label in its subject line but no accompanying spec or plan file. Recompute
right before committing, not once at the start of a session — concurrent
sessions share this counter (`working-conventions.md`), and a number that
was free five minutes ago may not be now.

**Concurrent-session collision.** If two sessions each compute the same
"next" number and both commit, the first commit to land on `main` keeps it.
The second is caught on the next `git fetch`/`pull` — `git log --all` will
show the number already used — and that session recomputes and renames its
own file **before** its own commit, never after one has already landed.
Never reuse a number, and never renumber one already committed to `main` —
commit messages and cross-links reference it from the moment it lands.
Revising an existing document in place keeps its number; only a genuinely
new document takes the next one. A document split across files shares the
parent's number with a `_N` part suffix rather than consuming N numbers
(`v6-gatekeeper_1…_12` are parts of one document, not twelve numbers) —
assigned once, at whichever part is written first.

### A spec and its plan may share a number

**Duplication is allowed across `specs/` and `plans/`, specifically for a
spec and the plan built from it.** A plan written from an already-numbered
spec reuses that spec's number directly — it's already known, no fresh count
needed. `v15-jinja-cutover-design.md` (spec) paired with
`v15-jinja-cutover.md` (plan) is the shape this produces; sixteen existing
pairs do this (`v0`, `v2`, `v5`, `v7`, `v8`, `v10`, `v30`–`v36`, `v39`,
`v44`). Reusing the spec's number for its plan is the natural reading of
"the `vN` work" — a reader can find both halves of one feature under one
number without a cross-reference.

A shared number is ambiguous when a spec spawns more than one plan
(`v15-jinja-cutover` in fact fed `v16-angular-migration`, a *different*
number, because the cutover itself was left to a later plan) or a plan draws
on more than one spec — those cases take the next free number the usual way,
computed fresh at that document's own creation, same command as above.

Still link a plan to its spec via the plan's `**Spec:**` header line even
though both may already carry the same number — it stays unambiguous where a
shared number alone is not (a plan can name exactly which of a spec's
several children it is, and the header survives a spec later feeding a
second, differently-numbered plan).

**Renaming a document is not renumbering it.** The 2026-08-13 sweep moved every
existing file to this layout and rewrote all 151 references across 57 files; the
numbers themselves were untouched. Two specs that had never had a number and no
sibling plan to inherit one from (`one-trade-per-ticker`, `admin-design-system`)
were retro-assigned `v19` and `v20` — the next free values — so no file is left
in the old format. Every document numbered before a numbering-scheme change
(2026-08-24's move to deferred numbering, and 2026-08-25's move back) keeps
the number it already has — each change governs what a *new* document does
going forward, never a retroactive renumbering.

## The plan's Goal section explains, it does not label

A plan's `**Goal:**` is a short paragraph block, not one sentence. It carries,
in plain prose: **why** the work exists (the problem or measured gap, with the
number or incident that showed it), **what changes** for the bot, the admin UI
or the operator once it ships, **how** it works at the level of the idea (the
approach, not the task list), **what it deliberately does not touch**
(non-goals), and **how we will know it worked** (the spec's `## Success`). A
reader who has not read the spec must be able to judge the plan from the Goal.

## The header block

Every new spec and plan carries three lines above its body.

**`Version:`** — `ui X.Y.Z · bot A.B.C`, copied from `VERSION.json` **as of the
commit that authors the document**. **Specs only — a plan carries no `Version:`
line.** It records which release the document was written against, so it is
never refreshed afterwards; a doc from July keeps July's numbers even while the
plan is still active. It is a historical stamp and **never a target**: nothing
at release time should read it. Documents predating this convention
(2026-08-08) were left unstamped rather than backfilled with versions that would
have to be reconstructed from git.

**`Bump:`** — the release **level** the work implies: `ui minor`, `bot patch`,
or `none`. Take it from "The three levels" in `working-conventions.md`, and
argue it from **observable difference, not the size of the feature**: a 400-line
spec whose whole effect is internal is a patch, and a one-flag spec that hands
every user a different product is a minor.

**Never write the numbers.** `Bump: bot patch (1.6.1 → 1.6.2)` is forbidden in a
plan: plans run for days beside other plans, and whichever releases first
invalidates every number the others wrote. v74 was authored against `bot 1.6.1`
predicting `1.6.2 → 1.6.3`; v73 closed the same day and took `1.6.2`, making
both figures wrong before a line of v74 was implemented. v69 predicted
`1.5.0 → 1.6.0` and has been stale since v70.

**The numbers are resolved at close-out**, by the release task, from the
`VERSION.json` on disk at that moment:

1. Read `VERSION.json` — never a plan header, never memory, never an earlier
   task's note.
2. Increment the line named by `Bump:` at the named level; leave the other line
   untouched.
3. Set that line's `*_updated` stamp to now, in the existing
   `YYYY-MM-DD HH-MM-SS` format.
4. Regenerate the version history (`scripts/dev/build_version_matrix.py`) and
   commit it **with** the bump. The local gate runs before the bump, so it
   structurally cannot catch a missed regeneration — this step is the only
   thing that does.

A release task that hard-codes a target version has not done step 1.

The bump used to be decided at release time, by whoever happened to be
committing, from a diff they were looking at rather than from the impact the work
was designed for. That is the worst moment to ask: the reasoning that answers it
was worked out during the brainstorm and has been out of context for days. So the
spec commits to a level up front and the release commit honours or overrides it
deliberately. Both are fine; a silent guess is not.

A spec that predicts a minor and lands as a patch is **not a failed prediction to
hide** — amend the line in the commit that closes the spec and say in one clause
why the impact came out smaller. That edit is the cheapest record of a thing this
repo gets wrong often: mistaking effort for impact. Release B is the standing
example — 20 templates and 10 test files deleted, correctly a patch, because
nobody was being served the thing that was removed.

Two cases the three levels do not spell out:

- **A spec that ships no running code bumps nothing.** Documentation, a
  measurement, a closed pre-registration, a plan concluding "do not build this" —
  all `Bump: none`. A negative result is a finished spec, not a release.
- **A spec spanning two components bumps both lines, separately graded.** `v23`
  is the live example: a data-model change plus an endpoint the Discord alert
  path also reads is a `bot` patch, while a chart the user looks at every day
  becoming a different chart is a `ui` minor. One document, two levels, two
  independent release commits.

**`Edge:`** — the profit mechanism the work buys, and its expected direction.
One of `expectancy`, `harvest`, `volume`, or `none (integrity)`; see
"Prioritise expectancy and win rate" in the root `CLAUDE.md` for what each
means and why expectancy is the objective while win rate is only a constraint.

Like `Bump:`, it is a **prediction made while the reasoning is still in
context**, not a label applied at release. And like `Bump:`, a wrong prediction
is amended in the closing commit with one clause saying why — a plan that
predicted `expectancy` and measured nothing is the most useful record this repo
can keep, because it is the exact shape of the mistake the one-shot budget
exists to make expensive.

`Edge: none (integrity)` is a first-class answer, not an admission. Repo
cleanup, a look-ahead test, a version-history fix and a closed pre-registration
all buy zero edge and are all worth doing. The line exists so that work
**states** it buys none, rather than borrowing the language of a profit
improvement it does not deliver. A spec that cannot name its mechanism has
usually not decided what it is for.

Note the two lines answer different questions and routinely disagree: a
negative result is `Bump: none` but often `Edge: expectancy` (removing a
negative-expectancy population is a profit improvement that ships no code),
while a UI refresh can be `Bump: ui minor` and `Edge: none (integrity)`.

**`Screen:`** — specs only, and only specs numbered **above v140** (earlier
ones are grandfathered by number). It sits directly under `Edge:` and names
the measured evidence that licensed the spec:

| `Edge:` | `Screen:` value |
|---|---|
| `expectancy` or `volume`, adding an entry strategy or a filter | `<ledger-id> SCREEN-PASS` — the id must sit in `docs/superpowers/results/preregistration-ledger.jsonl` with that verdict |
| `expectancy`, a **veto filter** licensed by an avoid screen (v214) | `<ledger-id> SCREEN-AVOID-PASS (veto)` — the row must carry `SCREEN-AVOID-PASS`; the literal `(veto)` marks a spec that adds a veto. The avoid label without `(veto)`, or `(veto)` beside a `SCREEN-PASS`, is rejected (`backtest-methodology.md` § Stage −2, avoid mode) |
| `expectancy` moving stops/targets, or `harvest` | `harvest-headroom <path>` — a results doc quoting the measured MFE headroom (`scripts/reports/runner_headroom.py`, `analytics/exit_quality.py`) the change claims to capture; the path must exist |
| `none (integrity)` | `exempt (integrity)` |
| `expectancy`, a **fill-timing veto** only: a rule decided by price action between the bot's alert and its fill (e.g. the next open), on the bot's own plans. A filter on signal-bar features, regime, sector or anything known at the alert is **not** exempt | `exempt (post-signal)` — the idea screen races events on any bar with no bot signal beneath them, so it cannot measure such a filter; the spec must instead clear Stage −1 reachability on the bot's own replay before any shot (partner, 2026-10-24, v192) |

`tests/hooks/test_spec_screen_header.py` fails a spec whose line is missing,
cites an absent ledger id or one whose verdict is not the cited label,
cites `SCREEN-AVOID-PASS` without `(veto)` or under an `Edge:` other than
`expectancy`, puts `(veto)` beside a `SCREEN-PASS`, cites a headroom path that
does not exist, or says `exempt` with an `Edge:` other than `none`. A split
spec carries the line in its `_0-index` part. Why the screen exists, its
pass rule and its one-shot discipline: `backtest-methodology.md` § Stage −2.

**Ladder citation (v238).** From v238's merge, a strategy spec whose
`Screen:` cites a `SCREEN-PASS` also cites, in its body, its
`ladder-<name>-r<N>` ledger rows and names the shape the ladder selected:
the bot's shape (rungs 1–4 hold and rung 4's paired difference to rung 2 is
not wholly below zero) or the orderable screened shape (rungs 1 and 2 hold).
A spec shipping the orderable screened shape also states the order set
placed at the alert (a market-on-open entry, a stop order and a limit target
at the alert's prices, the share count from the close-anchored risk, and the
broker's market-on-open cut-off); the time-cap exit (a closing order on
session `CAP` that the partner places or the bot pings, never a resting
order left to outlive the plan); that a `trail` idea is not shippable until
a nightly stop-update path exists; and the realised risk when the open gaps,
with its distribution. A documentation rule, not a header line
(`backtest-methodology.md` § Funnel stages, the replication ladder).

**`Panel:`** — specs only, and only specs numbered **v146 or above** (v145 and
earlier are exempt by number and never retrofitted). It sits directly under
`Screen:` and names one to three expert role skills (`skills-tools.md`
§ Expert roles), comma-separated:
`**Panel:** quant-researcher, veteran-trader, technical-analyst`. `/new-doc`
suggests the default for the spec's subject; the author may override it, and
the header records the final choice.

| Spec is about… | Default panel |
|---|---|
| New entry strategy or filter (`Edge: expectancy`) | quant-researcher, veteran-trader, technical-analyst |
| Exits, sizing, stops (`Edge: harvest`) | risk-manager, veteran-trader, quant-researcher |
| Alert volume or cadence (`Edge: volume`) | veteran-trader, financial-advisor, risk-manager |
| Earnings, catalysts, sector filters | fundamental-analyst, quant-researcher, risk-manager |
| Infra, schema, ops (`Edge: none (integrity)`) | staff-engineer, quant-engineer |
| Admin UI | ux-designer, staff-engineer, financial-advisor |

The panel runs through the `panel` skill at two fixed points. **Spec review:**
after the spec is committed and before the partner reviews it, the roles run
serially; Opus merges their findings, revises the spec, and records each
finding's outcome (`applied` / `rejected: <why>`) in a `## Panel review`
section of the spec. **Pre-close-out:** the same panel reviews the plan's full
diff (`main...<branch>`) and its recorded results, and an unresolved
`BLOCKING` finding stops `/close-out`. Any other time, `/panel` runs on demand.
`tests/hooks/test_spec_panel_header.py` fails a spec whose line is missing, is
not directly below `Screen:`, names fewer than one or more than three roles,
or names a skill that declares no `## Lens`. A split spec carries the line in
its `_0-index` part.

**`Model:`** — plans only, and only plans numbered **v146 or above**. It is
not a header-block line: it is the first line under every `### Task` heading,
`**Model:** <haiku|sonnet|opus> — <one-clause reason>`, chosen from the rubric
in `model-routing.md` (when a task matches more than one row, the higher tier
wins). `/task-brief` copies it into the brief and the controller dispatches
`task-implementer` at that tier; repeated review failures climb the
escalation ladder in the same doc. `tests/hooks/test_plan_model_stamp.py`
fails any task in such a plan, in any part, whose first non-blank line is not
a valid stamp.

**`## Parallelisation`** — its own section, below.

## How long a document may be

Every session that opens a plan pays for it in context. `CLAUDE.md`'s first
section exists because three documents here grew past the point where reading one
is affordable at all — `v3-cockpit` at 652 KB is roughly 170K tokens, more than a
whole context window for a single file.

| Document | Budget | Hard limit |
|---|---|---|
| Spec | ~350 lines / 20 KB | 500 lines — a spec is read **whole** |
| Plan **file** | 1000–1500 lines | **1500 lines**, no exceptions |
| Plan **task** (above v196) | ≤ 14 KB | **20 KB** (UTF-8 bytes, `### Task` to the next task or `# `/`## ` heading) — split into `<id>` + `<id>b` |
| **Plan** | — | no limit on tasks — add parts |

Over the limit, **split — do not compress.**

### The 1500-line cap is per file, not per plan

**No plan file may exceed 1500 lines.** A plan of any size is legal; a *file*
over 1500 lines is not. The cap is a line count rather than a task count or a
byte count because lines are what a `grep -A 120` window, a `sed -n` range and
a reviewer's scroll are all measured in, and because a task-count budget stops
predicting anything once tasks carry real test and implementation code — v67's
Part 2 came in at 4186 lines across 22 tasks, roughly 190 lines each, and no
task in it was verbose.

Aim for 1000–1500. A trailing file under 1000 is fine and normal — the split
falls where the task boundaries fall, and **a task is never split across
files.** Better a 700-line last file than a task whose test code is in one file
and its implementation in another.

**Splitting a part that is already numbered:** append a letter, not a new
number. `_2-trading-state.md` becomes `_2a-trading-state-trades.md`,
`_2b-trading-state-plans.md`, and so on. The letter is a file boundary only —
the part keeps its identity, its Alembic revision prefix, its task-id prefix
and its exit criteria. Put the part's `## Parallelisation`, its revision-id
table and its exit criteria in the `a` file, and give every later file a short
header pointing back at it rather than repeating them.

Task ids do not change when a file splits, so `/task-brief P2-07` and
`grep -rn "^### Task P2-07" docs/superpowers/plans/` both keep working without
anyone knowing which letter a task landed in. That is the property that makes
lettering cheap: **splitting a file must never change a task's address.**

**When splitting an existing file, verify no task was dropped.** A line-range
split silently loses whatever falls in a gap between two ranges. The check is
one command, and it is not optional:

```bash
for f in docs/superpowers/plans/<base>_*.md; do
  echo "$(basename $f): $(grep -o '^### Task [A-Z0-9-]*' $f | tr '\n' ' ')"
done
```

Read the ids across the files as one sequence. A missing id is a task that no
longer exists anywhere — and if the pre-split file was untracked, it is not in
git either.

### Why splitting, and not writing less

The first measurement here (v2–v24, 2.7–5.7 KB per task) concluded that cost per
task is near-constant, so trimming tasks buys nothing. **That premise is false from
at least v186 on.** Bytes per task, from each `### Task` heading to the next
`### Task` or `# Phase` (v196 spec):

| Plan | Tasks | Median KB/task | p90 KB/task | Max | Tasks > 14 KB | Plan size |
|---|---|---|---|---|---|---|
| v186 | 12 | 11.9 | 17.9 | 20.4 | 5 | 179 KB |
| v187 | 13 | 11.1 | 14.9 | 21.2 | 3 | 193 KB |
| v190 | 25 | 10.6 | 20.9 | 32.2 | 7 | 351 KB |
| v192 | 26 | 17.9 | 26.7 | 34.8 | 17 | 552 KB |
| v194 | 28 | 12.8 | 18.4 | 23.9 | 11 | 407 KB |
| v195 | 37 | 27.2 | 38.4 | 45.7 | 34 | 1146 KB |

About half of every plan is fenced code. Two things drive the cost. **Tasks got
fat**: a task that rewrites a whole component pastes the whole component.
**Plans got long**: writer output, part-writer re-reads and the controller's
bookkeeping all scale with the task count, and the 1500-line file cap only moves
tasks into more files (v195 has 22 parts).

So plans above v196 carry a cap checked by `plan_lint.py` in its one pass:
**a task is at most 20 KB** (aim 14 KB). v196 also capped a plan at 20 tasks; the
partner removed that on 2026-11-30, so a plan may have any number of tasks while
the task and file size limits stay.
Splitting is the lever. An over-cap task becomes two tasks, `<id>` and `<id>b`,
and a file past 1500 lines becomes more parts. **Compression stays forbidden.**
`superpowers:writing-plans` requires real test code, real implementation code and
exact file paths in every task, and a task thinned to hit a byte target becomes
the "add appropriate error handling" placeholder that skill exists to forbid.
A vague task costs the *executing* session far more than the bytes it saves.

A limit that a script checks in one pass costs less than a process that tries to
steer the writer. v193's slice/stat tooling was reverted for that reason, so the
caps add no new tool, flag or agent step.

### Splitting

Reuse the parent's number with a `_N` part suffix — `v6-gatekeeper_0-index` …
`_11` is the worked example: one document, one number, twelve files, each 25–30
tasks. Write a `_0-index` part carrying the header block, the goal, the global
constraints, the parallelisation map and a table of what lives in each part; put
the phases in the numbered parts. The original 822 KB monolith `v6-gatekeeper`
was split from was deleted outright rather than kept alongside the parts —
recover it from git history if a session ever genuinely needs the pre-split
version.

A spec over budget usually is not one spec. Check whether it is really two
subjects sharing a document — `v22` and `v23` were separated during their own
brainstorm for exactly this reason. Decompose first; split only what genuinely
cannot be decomposed.

### Being greppable is the other half

A plan is **never read whole** — `/task-brief E53` and
`grep -n "^### Task E53" -A 120` pull one task. That only works if the document is
mechanically addressable, so both forms are mandatory regardless of length:

- `### Task N: <name>` — one line, no variations, no prose before the colon.
- `# Phase N — <name>` for phase boundaries. **One hash, not two**, however wrong
  that looks beside the `##` sections around it. `CLAUDE.md` documents
  `grep -n "^# Phase"` as the way to orient in a plan, and every plan from
  `v2-unified-plan-engine` onward matches it. A plan using `## Phase` returns
  **zero** for that command and is invisible to the tool that exists to keep it
  out of context — the whole point of this section. (`v24` and `v25` were written
  with `##` and corrected; that is how this was found.)

## Saying what is parallelisable

**Every spec carries a `## Parallelisation` section**, and every plan built from
it repeats the grouping per phase. It names the groups whose tasks can be worked
at the same time, and — the half that actually matters — what forces everything
else to be sequential.

Without it the default is serial execution, because a session that cannot prove
two tasks are independent is right to assume they are not. The cost is real: a
phase of eight independent frontend tasks executed one at a time is eight round
trips for work that could have been three.

The dangerous failure is the other one. **Concurrent sessions share this working
tree** (see `working-conventions.md`), so two agents dispatched onto tasks that
touch the same file do not merge — the second overwrites the first, silently, and
the loss shows up later as a change that "did not take". Naming the groups is what
makes `superpowers:dispatching-parallel-agents` and `subagent-driven-development`
safe here rather than a gamble.

The test for putting two tasks in one group is **both** of:

1. **Disjoint files.** Not "different features" — different *files*. Two tasks
   that both edit `_tokens.scss` are sequential however unrelated they sound.
2. **No contract dependency.** Neither task consumes a symbol, token, endpoint or
   type the other introduces. A task that adds `--control-h` and a task that
   consumes it are sequential even though they touch different files.

Write it as groups, with the reason on the sequential edges:

```markdown
## Parallelisation

- **Group 1 (parallel):** A2, A3, A4 — one workspace file each, no shared file.
- **Sequential:** A1 before everything (introduces `--control-h`, which every
  other task consumes). A5 after Group 1 (the guard test asserts against rows
  those tasks convert; running it earlier fails for the right reason at the
  wrong time).
```

Be honest about a group of one. A phase that is genuinely a chain says so —
`Sequential throughout: each task consumes the previous task's payload field` —
and that sentence is worth as much as a wide group, because it stops the next
session re-deriving the dependency graph to find out.

## Context refs in a plan index (above v258)

The index of a plan numbered above 258 carries `## Context refs` directly after
the ledger: one fenced `text` block, one row per task. `context_pack.py` cuts
the part packs and the handoffs' code excerpts from it.

```text
V259-1 | part: 1 | code: +swingbot/core/x.py, swingbot/config.py | spec: Data flow | needs: -
V259-3 | part: 2b | code: swingbot/core/x.py::build_row, tests/x/test_x.py::+test_row | spec: Data flow; Tests | needs: V259-1
```

- The fields are the id, `part:`, `code:`, `spec:` and `needs:`, in this order,
  all five always present, separated by ` | `. `-` is an empty field.
- `part:` is the part file's suffix (`1`, `2b`); `0` for a single-file plan. It
  is the only source of the part-to-task mapping.
- `code:` holds comma-separated `path` or `path::Symbol` (`Class.method`
  allowed). A bare path yields the file's outline, never its body.
- `+` marks what the plan creates: `+path` or `+path::Symbol` for a new file,
  `path::+Symbol` for a new symbol in an existing file. Every new test is one.
  A mark is plan-wide: other rows may name the item without `+`.
- `spec:` holds heading texts of the spec without `#`, separated by semicolons.
- `needs:` holds the task ids whose ledger row (the contract) the task consumes.
- A split task `<id>b` without its own row uses the row of `<id>`.
- The ledger is prose with shortened paths and is not parsed for files.

`plan_lint.py` checks the grammar on every run: the section is present, every
ledger id has a row, every row has a ledger id, every `needs:` id is known. With
`--resolve-refs` it also checks that each path, Python symbol and spec heading
exists. The controller passes that flag once, when the index returns: executing
the plan renames and deletes code, so a later lint would fail for no defect.

## No full suite in a plan: the pipeline runs it

**A plan never schedules a full-suite task, Python or frontend.** The full
suites run in the CI pipeline (`.github/workflows/deploy.yml`, one job per suite
from `tests/suites.toml`, on push to `main`), which is faster than a local run
and names the failing tests directly. The per-task check is the narrow one only
— Python: `python scripts/dev/testrun.py file tests/test_<the file that task
touched>.py` (~7s), or `... fast` (~27s) when the blast radius genuinely crosses
files; frontend: `npm test -- --include <the one spec file that task touched>`.
Neither `... full` nor a bare `npm test` is a plan step.

A plan's last task is therefore its release/verification-by-pipeline task: the
plan-specific checks that are not unit tests (layout audit, post-deploy timing,
a measured claim) and the note that the pipeline is the gate. It carries no
"run the full suite" step.

**After the plan's branch is merged to `main` and pushed, Claude watches the
pipeline** (`working-conventions.md` § Pipeline watch): it follows the run to
its end, and on a failure reads the failing tests from the run log, fixes them
(re-running each alone with `testrun.py file`), commits, pushes and watches
again, until the run is green. The plan is not closed out before that.

**A full run triggered locally to chase a real, already-observed failure is
debugging, not a plan step.** It is the exception, never the schedule.

## When a plan stops being live

Everything about closing a document out — moving it to `implemented/`, the
`no-lift/` case for a plan whose code never reached `main`, and how worktrees
are named and removed — lives in `document-lifecycle.md`.
