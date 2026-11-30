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
`text` block, one row per task:

```text
V259-3 | code: swingbot/core/x.py::build_row, tests/x/test_x.py::test_row | spec: Data flow; Tests | needs: V259-1
```

- `code:` comma-separated `path` or `path::Symbol` (`Class.method` allowed). A
  bare path yields its outline, never its body.
- `spec:` semicolon-separated heading texts of the spec, without `#`.
- `needs:` task ids whose ledger row (the contract) the task consumes.
- `-` marks an empty field. All four fields are always present.

The ledger is prose with shortened paths (`+ draw-in.spec.ts`) and is **not**
parsed for files. A split task `<id>b` without its own row uses `<id>`'s row.

`plan_lint.py`, for plans numbered **258 and above**, fails on: a missing
section, a ledger id without a row, a row without a ledger id, a malformed
row, an unknown path, an unknown Python symbol, an unknown spec heading, or an
unknown `needs:` id. A path or symbol that a task creates is exempt when its
row says so with a `+` prefix (`+swingbot/core/new.py::f`).

## 2. `scripts/dev/context_pack.py`

Standard library only; no model calls.

```
context_pack.py part <index> <N> [--root <checkout>]
context_pack.py task <index> <id> --root <worktree>
```

**`part`** writes `.superpowers/ctx/<plan base>/part-<N>.md` under the main
checkout and prints its path, size and the unresolved count. Sections in order:
Global Constraints; this part's ledger rows; ledger rows of their `needs:`;
the named spec sections; the brief's Test patterns and Traps sections; Findings
(§ 3); Code; Unresolved; Over budget.

**`task`** prints one task's code excerpts to stdout, for the handoff.

- Excerpts are headed `path:start-end (blob <sha12>)`. The hash is
  `git hash-object` of the file on disk, so uncommitted edits count.
- Every run extracts from the current checkout; excerpts are never served from
  an earlier pack. The hash lets a reader see whether a file moved since.
- Python symbols resolve with `ast` (decorators included). Other text files
  resolve by the first whole-word match of the symbol, 15 lines before to 30
  after. No match: a `path` pointer under Unresolved.
- A symbol excerpt over 80 lines becomes its signature plus a
  `path:start-end` pointer.
- Budgets: part 40 KB, task 12 KB (UTF-8 bytes, decimal). Past the budget the
  largest excerpts become pointers, listed under Over budget. Nothing is
  dropped without a line saying so.
- Paths are resolved inside `--root` and rejected outside it. `.env*`, `data/`
  and `market_data/` are never read.

Exit 0 written; exit 2 with a one-line reason (no refs section, unknown part or
id, index missing). The controller then uses today's flow and logs
`CTX-FALLBACK <plan> <part|id>: <reason>` in `.superpowers/sdd/progress.md`.

## 3. Findings

When a writer looks up something its pack lacked, it appends one line to
`.superpowers/ctx/<plan base>/findings/part-<N>.md`:

```
path::symbol — one-sentence fact
```

One file per part, so two parallel writers never collide. Packs built later
include every other part's lines and resolve each reference against the current
checkout, within the same budget and after the task's own code. A malformed
line is shown as text, not resolved. The file is also the miss log: a line
means the index refs were incomplete. `.superpowers/` is gitignored; a lost
directory costs a rebuild, nothing else.

## 4. Plan writing flow

1. `plan-briefer` is unchanged.
2. `mode=index` writes Context refs; the controller lints and commits.
3. Before dispatching a pair, the controller runs `context_pack.py part` for
   both, then dispatches each with its pack path and the index path.
4. `mode=part` reads the pack first. It opens the spec, brief or index only for
   a named gap, batches lookups into few commands, and records each one under
   § 3. `## Handoff` in the index is still read.
5. No pack (exit 2): spec, index and brief, as today.

## 5. Execution flow

- `task_handoff.py` calls the `task` extractor with `--worktree` as root and
  fills the Code slot. On any extractor failure it leaves the slot marker, so
  `/task-brief` fills it as today.
- The already-filled guard (`_refuse_filled`) keys on the Preflight marker
  alone, since Code may be filled first. A handoff whose Preflight is unfilled
  may be regenerated.
- `/task-brief` fills Preflight, and Code only when its marker remains. It
  compares the excerpts with the task text and records wrong symbols as
  CORRECTED. Checks 3a-3l stay.
- `task-implementer` trusts Code first and batches further lookups (rule
  exists; the wording adds "one command, several ranges").
- `task-reviewer` reads the handoff up to the `## Code` line and stops. Code is
  already the last section, so no reorder is needed. It may read Code for a
  finding it cannot settle from the diff.

## 6. Measurement

`agent_cost.py --shared` prints, per plan and agent: runs, lookups per run,
looked-up KB per run, and the share already returned to an earlier agent on
that plan, by the method in § Why. Plan identity is the first `vN` in the
dispatch prompt; runs without one are counted as `unattributed`.

## Proof

Baseline: the 30 days to 2026-11-30, re-measured with `--shared` before any
agent file changes and recorded in this spec's `## Results`. Then the next two
plans that use packs, written up in `## Results`:

| Measure | Baseline | Target |
|---|---|---|
| `plan-writer mode=part` lookups per run | ~30 (all modes) | ≤ 18 |
| Repeated share of looked-up code | 58% | ≤ 30% |
| Tasks with a fix round | measured first | not higher |
| Plan-lint failures and `BLOCKED:` per plan | measured first | not higher |

**Revert rule:** if `mode=part` lookups per run fall by less than 25%, § 4
reverts in one commit and the extractor stays for § 5 only. Two plans are a
small sample, so this decides keep or revert and is not a precise saving.

## 7. Documents

- `.claude/agents/plan-writer.md`, `task-implementer.md`, `task-reviewer.md`,
  `.claude/skills/task-brief/SKILL.md`: the rules above, within their tested
  line budgets.
- `docs/claude/skills-tools.md` § Plan writing and § Dispatching a plan task;
  `document-conventions.md` gets the refs grammar.
- `.claude/skills/new-doc/SKILL.md`: its gate says a plan ends with a
  full-suite task. `CLAUDE.md` says no plan schedules one. The gate follows
  `CLAUDE.md`; `/close-out`'s description gets the same correction.
- Codex mirror in the same commits (`sync_codex.py`, `AGENTS.md`).

## Tests

- Refs parser: every field empty, malformed row, `b` fallback, `+` prefix.
- Resolver: function, method, class, decorated, missing symbol, syntax error in
  the target file, TS anchor, bare path, CRLF file, non-ASCII content.
- Safety: path traversal, absolute path, `.env`, `data/`.
- Packs: section order, both budgets, pointers listed, uncommitted edit changes
  the hash, missing brief, missing spec heading.
- Findings: two parts, malformed line, empty and absent file.
- Lint: each failure above; plan 257 and older unaffected.
- Handoff: Code filled, extractor failure leaves the marker, guard on Preflight.
- `agent_cost.py --shared`: repeated lines, same-agent repeats excluded, short
  lines ignored, unattributed runs.
- `test_handoff_wiring.py`, `test_agent_shape.py`, `test_skill_shape.py`,
  `test_codex_mirror.py` stay green with the new wording.

Every function stays below complexity 15.

## Out of scope

Writer effort levels, contract tasks, controller restarts, review tiers,
outcome logging, closed-pre-registration lookup. Each is separate so savings
stay attributable.
