# v258 — Shared context packs for plan writing and execution

**Version:** ui 1.51.0 · bot 2.20.2
**Bump:** none
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** staff-engineer, senior-engineer

## Why

Transcripts of the 30 days to 2026-11-30 (2,274 files; list-price weights, so
shares are ±2 points):

- `plan-writer` is about 38% of spend, the largest single item: 244 runs,
  about 30 lookups and 100 KB of looked-up code per run.
- 58% of the code lines (14.6 of 25 MB) returned to a plan writer had already
  been returned to an earlier agent on the same plan. Method: lines of 25+
  characters, line-number prefixes stripped, runs ordered by start time. Common
  lines match too, so this is an upper estimate.
- Repeated share of everything read: `task-reviewer` 60%, `task-implementer`
  32%, `task-brief` 24%. An agent repeats its own reading only 6-7%.

The brief does not prevent it: one file (median 30 KB) covers a whole plan,
every writer loads it beside the spec (19 KB) and index (35 KB), and nothing a
writer finds reaches the next writer.

Expected effect: 4-8% of total spend and faster plan writing. This is an
estimate, tested under § Proof.

## What does not change

Task content, size caps, Opus authorship, the 2-writer cap, model tiers, the
escalation ladder, and the two-phase flow. Agents keep all their tools. A pack
saves work; it never blocks work.

## 1. Context refs in the index

`plan-writer mode=index` adds `## Context refs` after the ledger, in a fenced
`text` block, one row per task, all five fields always present (`-` = empty):

```text
V259-3 | part: 2b | code: swingbot/core/x.py::build_row, tests/x/test_x.py::+test_row | spec: Data flow; Tests | needs: V259-1
```

- `part:` the part file's suffix (`1`, `2b`); `0` for a single-file plan. This
  row is the only source of the part-to-task mapping.
- `code:` comma-separated `path` or `path::Symbol` (`Class.method` allowed). A
  bare path yields its outline, never its body.
- `+` marks what the plan creates: `+path` or `+path::Symbol` for a new file,
  `path::+Symbol` for a new symbol in an existing file (every new test is one).
  It is plan-wide: once one row marks it, other rows may name it without `+`.
- `spec:` semicolon-separated heading texts of the spec, without `#`.
- `needs:` task ids whose ledger row (the contract) the task consumes.

The ledger is prose with shortened paths (`+ draw-in.spec.ts`) and is **not**
parsed for files. A split task `<id>b` without its own row uses `<id>`'s row,
and lint accepts that.

`plan_lint.py`, for plans numbered **above 258** (this plan is exempt: it is
written before the grammar exists):

- always checks grammar: section present, a row per ledger id (`b` exempt), no
  row without a ledger id, known `needs:` ids;
- with `--resolve-refs`, also checks that paths, Python symbols and spec
  headings exist. The controller passes it once, when the index returns. Later
  lints skip it, because executing the plan renames and deletes code.

## 2. The scripts

Standard library only; no model calls. Imports point one way:

- `scripts/dev/context_refs.py` (leaf, imports nothing local): refs grammar,
  path checks, symbol resolution. `plan_lint` imports it inside the refs check,
  so an import failure cannot stop the other lint checks.
- `scripts/dev/context_pack.py`: imports `context_refs` and `plan_lint`.
- `task_handoff.py` runs `context_pack.py` as a **subprocess** and never
  imports it, so a defect there cannot stop handoffs or `agent_cost.py`.

```
context_pack.py part <index> <suffix> [--root <checkout>]
context_pack.py task <index> <id> --root <worktree>
```

**`part`** writes `.superpowers/ctx/<plan base>/part-<suffix>.md` under the
main checkout and prints its path, size and unresolved count. Sections in
order: Global Constraints; this part's ledger rows; ledger rows of their
`needs:`; the named spec sections; the brief's `Test patterns` and `Traps`;
Findings (§ 3); Code; Unresolved; Over budget.

**`task`** prints one task's code excerpts to stdout, for the handoff.

- Excerpts are headed `path:start-end (blob <sha12>)`: SHA-1 of
  `b"blob <len>\0"` plus the bytes on disk, by `hashlib` (no git filters, no
  subprocess). Line numbers count `splitlines()` of the decoded text, CRLF
  included. Excerpts always come from the current checkout, never an old pack.
- Python symbols resolve with `ast`, decorators included. Duplicate names: the
  dotted path decides; for a bare name, module level first, then the first
  match, with the others listed as pointers.
- TS/JS symbols resolve only on a declaration (`function`, `class`,
  `interface`, `type`, `enum`, `const`, `let`, or a class member), SCSS on a
  selector or `@mixin`/`$var` definition. 5 lines before, 40 after. No
  declaration is Unresolved: never a guessed call site.
- A `+` item that exists yet is extracted; one that does not is skipped
  silently. A file a `needs:` task has not merged is Unresolved, not an error.
- A symbol over 80 lines becomes its signature plus a `path:start-end` pointer.
- Budgets: part 40 KB, task 12 KB (UTF-8 bytes, decimal). Largest code excerpts
  become pointers first, then findings bodies, then the brief's Test patterns,
  then spec sections; constraints and ledger rows never shrink. Each reduction
  is a line under Over budget.
- Paths: backslashes normalised, absolute and drive-letter paths rejected,
  symlinks resolved before the containment check against `--root`. Only files
  git tracks, or untracked and not ignored, are read. `.env*`, `data/`, `logs/`
  and `scripts/ops/ssh-hetzner.sh` are also denied by name, because some files
  under them are tracked (`.env.example`, `data/universe/`).

Exit 0 written; exit 2 with a one-line reason; exit 3 when nothing resolved to
an excerpt. `.superpowers/ctx/<plan base>/` is owned by the plan and removed by
`/close-out`.

## 3. Findings

When a writer looks up something its pack lacked, it appends one line to
`.superpowers/ctx/<plan base>/findings/part-<suffix>.md`:

```
path::symbol — one-sentence fact
```

The split is at the first ` — `. One file per part, so two parallel writers
never collide; packs for a pair are built before dispatch, so the two never see
each other's findings and no gain is expected there. Later packs include every
other part's lines, resolve references against the current checkout, and quote
the text under a line saying it is another agent's note: data, not
instructions. A malformed line is shown as text. Each line also records a miss
in the index refs. `.superpowers/` is gitignored; losing it costs a rebuild.

## 4. Plan writing flow

1. `plan-briefer` keeps its method. Its six brief sections get fixed `## <n>.
   <name>` headings (the form briefs already use), pinned by a test, since the
   pack finds two by name. A missing heading leaves that section out with a
   line under Unresolved.
2. `mode=index` writes Context refs; the controller runs
   `plan_lint.py <index> --resolve-refs` and commits.
3. Before dispatching a pair, the controller runs `context_pack.py part` for
   both and dispatches each with its pack path and the index path.
4. `mode=part` reads the pack first. It opens the spec, brief or index only for
   a named gap, batches lookups into few commands, and records each one under
   § 3. `## Handoff` in the index is still read.
5. No pack (exit 2 or 3): spec, index and brief, as today, and the controller
   logs `CTX-FALLBACK <plan> <part>: <reason>` in
   `.superpowers/sdd/progress.md`.

## 5. Execution flow

- `task_handoff.py` runs the `task` extractor with `--worktree` as root and
  fills the Code slot. On exit 2 or 3, a crash or a 30 s timeout it leaves the
  marker and prints `CTX-FALLBACK <plan> <id>: <reason>` before the path (the
  path stays the last line). The controller logs it.
- Slot and section detection is fence-aware and looks only inside the slot's
  own section: a task or excerpt quoting a marker or a `## Code` line never
  counts. `_refuse_filled` keys on the Preflight marker alone.
- `/task-brief`: its Step 1 stop rule ("either slot marker is already gone")
  becomes "the Preflight marker is gone". It fills Preflight, fills Code when
  that marker remains, and looks up the Unresolved entries of a pre-filled
  Code, writing them in Preflight. Wrong symbols are recorded as CORRECTED.
  Checks 3a-3l stay.
- `task-implementer`: trusts Code first (existing rule), batches further
  lookups: one command, several ranges.
- Filling Preflight moves Code down, so `/task-brief` then updates the
  `Code starts at line <n>` line: the first `## Code` line below `## Preflight`.
- `task-reviewer`: `## Environment` gains `Code starts at line <n>`; it reads
  the handoff up to that line. It may read Code for a finding it cannot settle
  from the diff.

## 6. Measurement

`scripts/dev/shared_lookups.py`, a separate module that reuses `agent_cost`'s
transcript discovery and de-duplication. Per plan, agent and writer mode: runs,
lookups per run, looked-up KB per run, and the share of **looked-up code**
already returned to an earlier agent on that plan (§ Why method).

- Reads of packs, briefs, specs, plans, handoffs and findings are excluded from
  both sides, so what the design shares cannot count as a repeat. An excerpt
  delivered in a pack and then looked up again does count, as `pack re-read`.
- Plan identity comes from the handoff, index or spec **path** in the dispatch
  prompt, never a bare `vN`; runs with none are `unattributed`.
- `--root` may repeat. Baseline and proof sum the same named config roots.

## Proof

Baseline: the 30 days to 2026-11-30, re-measured with § 6 before any agent file
changes and recorded in `## Results`, per mode. The § Why figures used a
looser method and are not the baseline. Then the next two plans that use packs:

| Measure | Target against the re-measured baseline |
|---|---|
| A. `mode=part` lookups per run | at least 25% lower (aim 40%) |
| B. Repeated share of looked-up code, writers | lower |
| C. Plan-lint failures and `BLOCKED:` per plan, writers | not higher |
| D. Tasks with a fix round; implementer `BLOCKED:` | not higher |

Two independent reverts, each one commit:

- **Writing (A or C fails):** the pack and findings wording leaves
  `plan-writer.md` and `skills-tools.md`, and the controller stops building
  part packs. Refs and their lint **stay**, because § 5 reads them.
- **Execution (D fails):** the `task_handoff.py` subprocess call and the
  `/task-brief`, implementer and reviewer wording revert. The fence-aware slot
  matching stays; it is a fix in its own right.
- **Both:** refs authoring and the refs lint go too.

Two plans are a small sample. A count that is higher by chance still reverts;
that errs toward today's flow.

## 7. Documents

- `.claude/agents/plan-writer.md`, `plan-briefer.md`, `task-implementer.md`,
  `task-reviewer.md`, `.claude/skills/task-brief/SKILL.md` and
  `close-out/SKILL.md` (ctx removal), within their tested line budgets.
- `docs/claude/skills-tools.md` § Plan writing and § Dispatching a plan task;
  `document-conventions.md` gets the refs grammar.
- Codex mirror in the same commits (`sync_codex.py`, `AGENTS.md`).
- **Own commit, unrelated to packs:** `new-doc/SKILL.md`'s gate says a plan
  ends with a full-suite task and `/close-out`'s description assumes one.
  `CLAUDE.md` says no plan schedules one; both follow it.

## Tests

- Refs: every field empty, malformed row, `b` fallback, `+path`,
  `path::+Symbol`, plan-wide `+`, part suffix `2b`, single file `0`.
- Resolver: function, method, class, decorated, property setter, same name in
  two classes, missing symbol, target with a syntax error, TS declaration vs
  import and call site, SCSS, bare path, CRLF, non-ASCII.
- Safety: `..`, symlink out of root, absolute, drive letter, backslashes,
  ignored file, `.env`.
- Packs: section order, both budgets and the shrink order, pointers listed,
  an uncommitted edit changes the hash, missing brief heading, missing spec
  heading, exit 2 and 3.
- Findings: two parts, first ` — ` split, malformed line, empty and absent file.
- Lint: each failure above, `--resolve-refs` on and off, plan 258 and older
  unaffected, import failure of `context_refs` leaves other checks running.
- Handoff: Code filled, each fallback prints its line and keeps the marker,
  path stays the last line, guard on Preflight, quoted markers and a quoted
  `## Code` in task text, the Code line number.
- `shared_lookups.py`: repeats, same-agent repeats excluded, short lines
  ignored, excluded files, `pack re-read`, path identity, two roots.
- Changed with the behaviour: `test_task_handoff_render.py` (Code slot is last
  text), `test_task_handoff_cli.py` (both slots), `test_handoff_wiring.py`
  (slot wording). Kept green: `test_agent_shape.py`, `test_skill_shape.py`,
  `test_codex_mirror.py`.

Every function stays below complexity 15.

## Out of scope

Writer effort levels, contract tasks, controller restarts, review tiers,
outcome logging, closed-pre-registration lookup. Each is separate so savings
stay attributable.

## Results

### Baseline

Measured 2026-12-02 10:58 UTC with `scripts/dev/shared_lookups.py`, before any agent, skill or
document wording changed. Window 2026-11-01 to 2026-11-30, inclusive, on each
run's first timestamp. Summed config roots: `config-bo`, `config-meo`,
`config-personal` and `config-work` under `E:/Claude/claude-config/`, each with
its worktree project folders. The readback repeats it with its own dates and `--plan`:

```
python scripts/dev/shared_lookups.py --root E:/Claude/claude-config/config-bo --root E:/Claude/claude-config/config-meo --root E:/Claude/claude-config/config-personal --root E:/Claude/claude-config/config-work \
  --since 2026-11-01 --until 2026-11-30 \
  --cache E:/Documents/Private/Projects/Discord-Bot/.superpowers/shared-lookups
```

Runs: 2030; unattributed: 120 (5.9%); unparsed events: 0

- A. `mode=part` lookups per run: 18.5 (202 runs)
- B. Repeated share, writers: 36.6%
- C. Per plan, writers: 5.07 lint failures, 0.16 BLOCKED (56 plans)
- D. Per plan: 2.16 tasks with a fix round, 0.70 implementer BLOCKED (43 plans)

Measure D counts only plans that have `task-implementer` runs: both its fix
rounds and its BLOCKED count are taken over those plans, and a fix round in a
plan with no implementer run is left out (a user ruling, commit 8d5da693).

The figures in the Why section used a looser method and are not this baseline. Lookups
here are code lookups; reads of packs, handoffs, briefs, specs and plans are
`doc_reads_per_run`. Unattributed runs have no plan path in their dispatch
prompt and stay out of measures A-D and of every share. The measures are over
attributed runs, so A can differ from the `(all)` row, which counts all.
Runs still open at the measuring time are counted as far as they had got.

| plan | agent | mode | runs | lookups_per_run | doc_reads_per_run | kb_per_run | repeated_share | pack_reread_share | lint_failures | blocked | fix_rounds | unparsed |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| (all) | Explore | - | 9 | 37.1 | 3.0 | 161.8 | 0.0% | 0.0% | 0 | 0 | 0 | 0 |
| (all) | backtest-runner | - | 16 | 13.4 | 0.1 | 7.4 | 0.0% | 0.0% | 0 | 0 | 0 | 0 |
| (all) | expert-reviewer | - | 238 | 7.1 | 1.5 | 33.4 | 37.8% | 0.0% | 0 | 0 | 0 | 0 |
| (all) | general-purpose | - | 375 | 4.8 | 1.9 | 19.0 | 62.1% | 3.0% | 0 | 0 | 0 | 0 |
| (all) | plan-briefer | - | 44 | 29.2 | 5.4 | 165.8 | 15.6% | 0.0% | 0 | 0 | 0 | 0 |
| (all) | plan-writer | - | 7 | 18.6 | 15.9 | 65.0 | 17.3% | 0.0% | 2 | 0 | 0 | 0 |
| (all) | plan-writer | index | 50 | 9.5 | 9.1 | 33.5 | 46.8% | 0.0% | 11 | 0 | 0 | 0 |
| (all) | plan-writer | part | 202 | 18.5 | 17.0 | 71.5 | 35.8% | 0.0% | 272 | 9 | 0 | 0 |
| (all) | prod-inspector | - | 19 | 16.4 | 0.0 | 37.9 | 0.0% | 0.0% | 0 | 0 | 0 | 0 |
| (all) | scout | - | 3 | 2.3 | 0.0 | 23.0 | 0.0% | 0.0% | 0 | 0 | 0 | 0 |
| (all) | task-implementer | - | 579 | 10.3 | 1.4 | 14.7 | 43.7% | 5.0% | 0 | 30 | 0 | 0 |
| (all) | task-reviewer | - | 474 | 3.3 | 1.5 | 10.5 | 48.8% | 9.5% | 0 | 2 | 93 | 0 |
| (all) | test-runner | - | 12 | 14.5 | 0.3 | 10.4 | 0.0% | 0.0% | 0 | 0 | 0 | 0 |
| (all) | web-fetch | - | 2 | 0.0 | 0.0 | 0.0 | 0.0% | 0.0% | 0 | 0 | 0 | 0 |

## Panel review

2026-11-30, at c7745882. `staff-engineer` (opus) and `senior-engineer`
(sonnet): 4 BLOCKING, 20 ADVISORY; merged where both raised the same point.

BLOCKING

- staff-engineer: reverting § 4 starves § 5 while lint demands refs -- applied (Proof)
- staff-engineer: § 5 has no revert rule -- applied (Proof, execution revert)
- senior-engineer: packs inflate the repeated-share metric; baseline not per mode -- applied (§ 6, Proof)
- senior-engineer: `+` cannot mark a new symbol in an existing file -- applied (§ 1)

ADVISORY

- staff-engineer: gate 258 catches this plan -- applied (above 258)
- staff-engineer: `b` fallback contradicts the lint rule -- applied
- staff-engineer: lint verdict drifts as the plan executes -- applied (`--resolve-refs`)
- staff-engineer: `/task-brief` stop rule would block every handoff -- applied (§ 5)
- staff-engineer: substring slot match can overwrite filled work -- applied (§ 5)
- staff-engineer: hollow extraction is worse than today -- applied (exit 3, Unresolved lookup, signal)
- staff-engineer: brief headings are an unpinned contract; shrink order -- applied (§ 2, § 4)
- staff-engineer, senior-engineer: part-to-task mapping unspecified -- applied (`part:` field)
- staff-engineer, senior-engineer: import cycle and shared parser -- applied (§ 2)
- staff-engineer: file reach, ctx lifecycle, config roots -- applied (§ 2, § 6, § 7)
- senior-engineer: first-match TS anchor is silently wrong; duplicate names -- applied (§ 2)
- senior-engineer: `git hash-object` filters and CRLF lines -- applied (§ 2)
- senior-engineer: symlinks and Windows paths -- applied (§ 2, Tests)
- senior-engineer: existing tests that must change -- applied (Tests)
- senior-engineer: unmerged `needs:` files -- applied (Unresolved, § 2)
- senior-engineer: measurement module and plan identity -- applied (§ 6)
- senior-engineer: findings split rule, quoting, pair visibility -- applied (§ 3)
- senior-engineer: unrelated wording fix in its own commit -- applied (§ 7)
