# v258 — Shared context packs for plan writing and execution (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** none
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-11-30-v258-shared-context-packs-design.md](../specs/2026-11-30-v258-shared-context-packs-design.md)
**Brief:** `.superpowers/briefs/2026-11-30-v258-shared-context-packs.md`

## Goal

Writing plans is the largest single token cost on this repo. In the 30 days
to 2026-11-30, `plan-writer` took about 38% of spend: 244 runs, each making
about 30 lookups and pulling in about 100 KB of code. By a loose measure, 58%
of the code lines handed to a writer had already been handed to an earlier
agent on the same plan. The brief does not stop this: one file covers a whole
plan, every writer loads all of it, and nothing one writer discovers reaches
the next. Reviewers and implementers repeat reading too.

Once this ships, the plan index carries a `## Context refs` block naming, for
each task, the code, spec sections and contracts it needs. A script turns
those rows into a small pack per plan part, read by the part writer instead of
the whole spec, brief and index, and into the code excerpts of each task
handoff, which `/task-brief` then only has to check and complete. A lookup a
writer still has to make becomes a one-line finding the later packs include.
The bot, the admin UI and production do not change at all.

The idea is that the index author already knows which code each task touches,
so naming it once as a checkable reference is cheaper than letting every agent
find it again. Excerpts are always cut fresh from the current checkout by
standard-library scripts with no model calls, so a pack is built from the code
as it is. A pack saves work and never blocks it: every failure falls back to
today's flow and logs one `CTX-FALLBACK` line.

This plan leaves alone task content, size caps, Opus authorship, the two-writer
cap, model tiers, the escalation ladder and the two-phase flow; agents keep
all their tools. Writer effort, contract tasks, review tiers and outcome
logging are separate work, so savings stay attributable.

Success is measured, not assumed. Before any agent wording changes, a new
script records a baseline for the same 30 days. The next two plans that use
packs must show `mode=part` lookups per run at least 25% lower (aim 40%), a
lower repeated share of looked-up code, and no rise in writer lint failures,
`BLOCKED:` returns or tasks needing a fix round. A miss reverts the writing
half or the execution half on its own. Expected effect: 4-8% of total spend.

## Architecture

- `scripts/dev/shared_lookups.py` measures (part 1). It reuses `agent_cost`'s transcript discovery and de-duplication and writes nothing but its own cache.
- `scripts/dev/context_refs.py` is the leaf (part 2): refs grammar, safe paths, symbol resolution, Markdown sections. It imports nothing local. `plan_lint` imports it **inside** the refs check only.
- `scripts/dev/context_pack.py` (part 3) imports `context_refs` and `plan_lint`; it has the `part` and `task` commands.
- `scripts/dev/task_handoff.py` (part 4) runs `context_pack.py task` as a **subprocess** and never imports it.
- Agent, skill and document wording comes last (part 5), each with its Codex mirror, cut so that either half reverts alone.

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-11-30-v258-shared-context-packs_1-measurement.md` | V258-1..V258-5 (with V258-4b) | `shared_lookups.py` and the recorded baseline |
| 2 | `2026-11-30-v258-shared-context-packs_2-context-refs.md` | V258-6..V258-8 | `context_refs.py`: grammar, paths, Python symbols |
| 2b | `2026-11-30-v258-shared-context-packs_2b-refs-lint.md` | V258-9..V258-11 | `context_refs.py`: web symbols, checks; the lint |
| 3 | `2026-11-30-v258-shared-context-packs_3-context-pack.md` | V258-12..V258-14 (with V258-13b) | `context_pack.py`: excerpts, `task`, part sections |
| 3b | `2026-11-30-v258-shared-context-packs_3b-findings-budget.md` | V258-15, V258-16 | `context_pack.py`: findings, budget, `part` |
| 4 | `2026-11-30-v258-shared-context-packs_4-handoff.md` | V258-17..V258-19 (with V258-19b) | `task_handoff.py` |
| 5 | `2026-11-30-v258-shared-context-packs_5-wording.md` | V258-20..V258-24 | agents, skills, docs, Codex mirror |
| 5b | `2026-11-30-v258-shared-context-packs_5b-closeout-suite.md` | V258-25, V258-26 | `/close-out` ctx removal; full-suite wording |

## Global Constraints

- Python 3.11+, standard library only in every new script; no model calls, no network.
- **No edit under `.claude/agents/`, `.claude/skills/`, `docs/claude/`, `CLAUDE.md`, `AGENTS.md` or their mirrors before V258-5 is done** (the baseline is recorded).
- Imports point one way: `context_refs` imports nothing local; `context_pack` imports `context_refs` and `plan_lint`; `task_handoff` and `agent_cost` never import `context_pack` or `context_refs`.
- Budgets: part pack 40 KB, task excerpts 12 KB (40_000 / 12_000 UTF-8 bytes, decimal). A symbol over 80 lines is its signature plus a pointer. TS/JS and SCSS excerpts: 5 lines before the declaration, 40 after.
- The refs lint applies to plans numbered **above 258**. Plan 258 and older, this one included, are unaffected and need no refs block.
- `context_pack.py` exits 0 written, 2 with a one-line reason, 3 when nothing resolved to an excerpt. `task_handoff.py` gives it 30 s.
- `CTX-FALLBACK <plan> <part or id>: <reason>` is the exact fallback line; `task_handoff.py` prints it before the path, and the path stays the last line.
- New test files go in `tests/dev/` (suite `dev-setup`), loaded by `importlib.util.spec_from_file_location` or run by subprocess, like `tests/dev/test_plan_lint.py`. `tests/scripts/` (suite `tooling`) holds 1196 of 1200 tests: changes there edit existing tests and add at most one. Never raise `max_tests`.
- Tests build their own checkouts under `tmp_path` (`git init`); a symlink test skips when the OS refuses to create one. No database, no network.
- Text is UTF-8; stdout of the new scripts is written as UTF-8 bytes (`sys.stdout.buffer`), because Windows consoles are not. Tests decode it so.
- AGENTS.md is 33,011 bytes now; from V258-20 on it stays at or under 32,768 bytes, by condensing redundant wording without dropping a rule. `close-out` and `new-doc` `SKILL.md` stay at 80 lines or fewer; `CLAUDE.md` gets no line.
- Every `.claude/agents|skills` edit runs `python scripts/dev/sync_codex.py` and the mirror goes in the same commit. The main tree had four unrelated modified `.agents/skills/*` files (`alert-surface`, `exit-harvester`, `screen`, `trade-scout`): never stage or restore them.
- Strings `tests/hooks/test_handoff_wiring.py` pins must survive every wording edit, unless the task changes that test.
- Complexity below 15 for every function written or changed (`python scripts/dev/complexity_gate.py`).
- Verification per task: `python scripts/dev/testrun.py file <test>`. No task runs the full suite; CI does.
- Work in the plan's worktree; nothing is committed on `main` by an implementer. Each task ends in its own scoped commit on the worktree branch, tagged as § Commit tags says.

## Contracts

Final names and signatures. A part may add private helpers, never change these.

`scripts/dev/shared_lookups.py` (V258-1..V258-4):

```python
class Lookup(NamedTuple):
    lines: tuple[tuple[str, int], ...] # (line key, UTF-8 bytes) of lines of MIN_LINE+ characters
    size: int                          # UTF-8 bytes of the whole result
class Outcomes(NamedTuple):
    lint_failures: int = 0
    blocked: int = 0
    findings: int = 0                  # reviewer `VERDICT: FINDINGS`
class Run(NamedTuple):                 # V258-1, one subagent transcript, reduced
    run_id: str                        # transcript file stem; the de-dup key across roots
    agent: str
    mode: str                          # "index", "part" or "-" (only plan-writer has a mode)
    plan: str                          # "2026-11-30-v258-shared-context-packs" or UNATTRIBUTED
    task: str                          # task id from a handoff path, else ""
    started: str                       # first timestamp, "" when none
    lookups: tuple[Lookup, ...]        # code lookups only
    doc_reads: int                     # lookups of excluded files
    delivered: frozenset[str]          # line keys received from packs and handoffs
    unparsed: int                      # events agent_cost could not parse
    outcomes: Outcomes                 # V258-3 fills it; V258-1 leaves Outcomes()

UNATTRIBUTED = "unattributed"
MIN_LINE = 25
EXCLUDED_RE                            # .superpowers/(ctx|briefs|sdd)/ and docs/superpowers/(specs|plans)/, / or \
def plan_identity(prompt: str) -> tuple[str, str]        # (plan, task id or "")
def run_mode(agent: str, prompt: str) -> str
def line_keys(text: str) -> tuple[tuple[str, int], ...]
def is_code_lookup(name: str, tool_input: Mapping) -> bool
def read_run(run: agent_cost.RunFile) -> Run             # V258-1

class Repeat(NamedTuple):              # V258-2
    bytes: int; repeated: int; pack_reread: int          # bytes over lines of MIN_LINE+ characters
def repeats(runs: Sequence[Run]) -> dict[str, Repeat]    # run_id -> Repeat

def count_outcomes(events: Sequence[agent_cost.Event], agent: str) -> Outcomes   # V258-3
def fix_round_tasks(runs: Sequence[Run]) -> dict[str, set[str]]                  # plan -> task ids

class Row(NamedTuple):                 # V258-4, one line of the table; plan "(all)" = total
    plan: str; agent: str; mode: str; runs: int; lookups_per_run: float
    doc_reads_per_run: float; kb_per_run: float; repeated_share: float; pack_reread_share: float
    lint_failures: int; blocked: int; fix_rounds: int; unparsed: int
def project_roots(config_root: Path, slug: str) -> list[Path]   # projects/<slug> and projects/<slug>--claude-worktrees-*
def load_runs(config_roots, slug, since, until, cache: Path | None) -> list[Run]
def table(runs: Sequence[Run]) -> list[Row]
def main(argv: list[str] | None = None) -> int
```

`scripts/dev/context_refs.py` (V258-6..V258-10):

```python
class RefsError(Exception): ...
class CodeItem(NamedTuple):            # V258-6
    path: str; symbol: str | None
    new_file: bool; new_symbol: bool   # +path or +path::Symbol; path::+Symbol
class RefRow(NamedTuple):
    task_id: str; part: str
    code: tuple[CodeItem, ...]; spec: tuple[str, ...]; needs: tuple[str, ...]
def parse_code_item(raw: str) -> CodeItem                 # RefsError when malformed
def parse_refs(text: str) -> tuple[list[RefRow], list[str]]   # rows, problems; no section -> ([], [one problem])
def row_for(rows: Sequence[RefRow], task_id: str) -> RefRow | None   # falls back from <id>b to <id>
class Marks(NamedTuple):
    files: frozenset[str]; symbols: frozenset[tuple[str, str]]
def plan_marks(rows: Sequence[RefRow]) -> Marks
def is_marked(item: CodeItem, marks: Marks) -> bool       # a marked file covers every symbol in it

def normalise_path(raw: str) -> str                       # V258-7; / separators; RefsError on absolute, drive, `..`
def listed_files(root: Path) -> frozenset[str]            # git ls-files --cached --others --exclude-standard
def safe_path(root: Path, rel: str, listed: frozenset[str]) -> Path   # RefsError: unlisted, denied, escapes root, missing
def decode(data: bytes) -> str                            # UTF-8, leading BOM dropped; RefsError otherwise

class Span(NamedTuple):                # V258-8; 1-based, inclusive
    start: int; end: int
class Match(NamedTuple):
    span: Span; signature: Span; others: tuple[Span, ...]
def resolve_python(text: str, symbol: str) -> Match | None    # RefsError on a syntax error
def outline_python(text: str) -> list[tuple[Span, str]]       # (span, first signature line)

def resolve_web(path: str, text: str, symbol: str) -> Match | None   # V258-9; TS/JS and SCSS
def resolve(path: str, text: str, symbol: str) -> Match | None       # by suffix; other suffix -> None
def outline(path: str, text: str) -> list[tuple[Span, str]]          # any suffix; [] when it has none

def md_headings(text: str) -> list[tuple[int, str, int]]  # V258-10; (level, text, 1-based line), fence-aware
def md_section(text: str, heading: str) -> str | None     # body with its heading, to the next same-or-higher level
def brief_section(text: str, name: str) -> str | None     # `## <n>. <name>`
def check_grammar(text: str, ledger_ids: Sequence[str]) -> list[str]
def check_resolution(rows: Sequence[RefRow], root: Path, spec_text: str) -> list[str]
```

`scripts/dev/plan_lint.py` (V258-11):

```python
REFS_ABOVE = 258
def refs_problems(index: Path, head: str, resolve: bool) -> list[str]
def lint(any_file: Path, resolve_refs: bool = False) -> list[str]
```

`scripts/dev/context_pack.py` (V258-12..V258-16):

```python
PART_BUDGET = 40_000; TASK_BUDGET = 12_000; MAX_SYMBOL_LINES = 80
class PackError(Exception): ...        # main() exits 2 with it
class Excerpt(NamedTuple):             # V258-12
    path: str; span: Span; blob: str   # blob = first 12 hex characters
    body: str                          # fenced, fence longer than any run inside
    pointers: tuple[str, ...]          # "path:start-end" lines, duplicates of a bare name
class Resolution(NamedTuple):
    excerpts: list[Excerpt]; unresolved: list[str]   # "path::Symbol -- reason"
def blob_sha(data: bytes) -> str       # 40 hex, sha1(b"blob <len>\0" + data)
def extract(row: RefRow, marks: Marks, root: Path, listed: frozenset[str]) -> Resolution
def render_excerpt(excerpt: Excerpt) -> str          # heading line `path:start-end (blob <sha12>)`
def pointer(excerpt: Excerpt) -> str                 # "path:start-end"

class Plan(NamedTuple):                # V258-13
    base: str; index: Path; index_text: str; rows: tuple[RefRow, ...]
    ledger: dict[str, str]             # task id -> its ledger row line, in ledger order
    spec_text: str; brief_text: str | None
def main_checkout(start: Path) -> Path
def load_plan(index: Path, main_root: Path) -> Plan  # PackError: no index, no or malformed refs, no spec
def task_text(plan: Plan, task_id: str, root: Path) -> str   # PackError on an unknown id; "" when nothing resolved
def main(argv: list[str] | None = None) -> int       # V258-13b wires `task`, V258-16 wires `part`

class Section(NamedTuple):             # V258-14
    name: str; body: str; pointer: str # pointer replaces the body when the budget shrinks it
def part_sections(plan: Plan, suffix: str, root: Path) -> tuple[list[Section], Resolution]

class Finding(NamedTuple):             # V258-15
    raw: str; item: CodeItem | None; fact: str       # item None = malformed, shown as text
def parse_findings(text: str) -> list[Finding]
def other_findings(ctx_dir: Path, suffix: str) -> list[tuple[str, list[Finding]]]   # (part suffix, findings)
def findings_sections(plan: Plan, suffix: str, root: Path, main_root: Path) -> list[Section]

def part_text(plan: Plan, suffix: str, root: Path, main_root: Path) -> tuple[str, int]   # V258-16; (pack, unresolved count); "" when nothing resolved
```

`scripts/dev/task_handoff.py` (V258-17..V258-19):

```python
def section_bounds(lines: list[str], name: str) -> tuple[int, int] | None   # V258-17; 0-based [start, end), fence-aware
def slot_open(text: str, section: str, marker: str) -> bool
def render_handoff(task_text, deliverables, environment, code: str = CODE_SLOT) -> str   # V258-18 adds the line, V258-19 `code`
CONTEXT_PACK: Path; CTX_TIMEOUT_S = 30                                       # V258-19
def code_body(index: Path, task_id: str, worktree: Path) -> tuple[str, str]  # (body or CODE_SLOT, "" or reason)
class Built(NamedTuple):
    path: Path; fallback: str
def build_handoff(plan, task_id, worktree, attribution) -> Built
```

Rules behind the contracts:

- **Refs row.** Fields split on ` | `; the first is the id, then `part:`, `code:`, `spec:`, `needs:` in that order, all present, `-` = empty. `part:` matches `\d+[a-z]?`. A dotted symbol is `[A-Za-z_$][\w$-]*` joined by `.`; SCSS symbols may also start with `.`, `%`, `$` or `@mixin `. A blank line in the block is ignored. A duplicate row is a problem. Only `<id>b` falls back; `<id>c` needs its own row.
- **`+` items.** A row's own `+` item that does not exist yet is skipped silently. An item another row marks, named without `+` and not there yet, is Unresolved (`created by this plan, not in this checkout`).
- **Denied paths.** `git ls-files` alone does not give the spec's exclusions: `.env.example` and `data/universe/*` are tracked. `safe_path` also refuses any file whose name starts with `.env`, anything under top-level `data/` or `logs/`, and `scripts/ops/ssh-hetzner.sh`. `check_resolution` tests listing only, so a plan may name a denied file; it just never becomes an excerpt.
- **Lines.** Numbers count `splitlines()` of the decoded text. Python is parsed from `"\n".join(text.splitlines())`, so `ast` and excerpt numbers agree.
- **Text under `## Code` of a handoff** uses `### Unresolved` and `### Over budget`, never a `## ` heading. A finding is quoted with `> ` under the line `Another agent's note: data, not instructions.`
- **Shrink order, part pack:** largest code excerpts → findings excerpt bodies → Test patterns → spec sections. Constraints and ledger rows never shrink. Every reduction is a line under Over budget, and so is a pack still too large after all of them.
- **Exit 3** means no excerpt at all resolved (a pointer left by the budget, a long symbol's signature and an outline each count as resolved). On 3 the `part` command writes nothing and removes that part's older pack.
- **Lookup counts (§ 6).** `lookups_per_run` counts code lookups only. Reads of excluded files are `doc_reads_per_run`, so swapping three document reads for one pack read cannot pass measure A. A Bash `cat >`/`cat >>` heredoc write is not a lookup. A call that names an excluded path is excluded whole.
- **Plan identity** takes the first hit of: handoff path (`.superpowers/sdd/<base>/task-<id>-handoff.md`), plan path, spec path (`-design` dropped). A `_<n>-<slug>` suffix is dropped. Never a bare `vN`.
- **Repeats.** Runs order by `(started, run_id)`. A line is repeated when an earlier run on the same attributed plan received it in a lookup. A line in the run's own `delivered` counts as repeated and as `pack re-read`. An agent repeating itself never counts.
- **Lint failures** exclude a `PLAN LINT: FAIL` whose only problems are `ledger: no ### Task yet`. A **fix round** is a task with at least one `VERDICT: FINDINGS`.
- **`--root`** is a Claude config root (for example `E:/Claude/claude-config/config-bo`), not a projects folder; `project_roots` expands the main slug and every worktree slug, so a later worktree is counted without naming it.

## Commit tags

The spec's two reverts must be possible as one commit each, so the tasks that
would revert carry a tag at the end of their commit subject:

- `[ctx-writing]`: V258-23 and its follow-up fixes.
- `[ctx-execution]`: V258-19, V258-19b, V258-24 and their follow-up fixes.
- `[ctx-refs]`: V258-11, V258-22 and their follow-up fixes.

A revert takes every commit carrying the tag, newest first; a fix to lines a
tagged commit owns is its own commit ending its subject with that tag. A tagged
commit contains nothing else. V258-17 and V258-18 are untagged: the
fence-aware slot matching stays, and the Code line number is harmless alone.

## Parallelisation

Run strictly in id order, one implementer at a time (partner's standing rule).
Every edge is real:

- V258-1 → 2 → 3 → 4: one file, `shared_lookups.py`, each on the previous task's types.
- V258-4 → V258-5: the baseline needs the finished script. V258-5 → everything in part 5: no wording changes before the baseline.
- V258-6 → 7 → 8 → 9 → 10: one file, `context_refs.py`. V258-10 → V258-11: the lint calls `check_grammar` and `check_resolution`.
- V258-10 → V258-12 → 13 → 14 → 15 → 16: one file, `context_pack.py`, on the leaf.
- V258-17 → 18 → 19 → 19b: one file, `task_handoff.py`. V258-13b → V258-19 and 19b: they run the `task` command. V258-19b → V258-24: the wording describes it.
- V258-20 → 21..26: the AGENTS.md room is made before any mirror line is added. V258-11 → V258-22, V258-16 → V258-23, V258-19b → V258-24: wording names shipped commands. V258-22 and V258-23 both edit `plan-writer.md` and `skills-tools.md`; V258-25 and V258-26 both edit `close-out/SKILL.md`.

Part files may be **written** in pairs: 1+2 (2b was cut from 2), 3+4, then 5.

## Task ledger

| Id | Title | Part | Model | Files (C create, M modify) | Symbols for later tasks |
|---|---|---|---|---|---|
| V258-1 | Reduce a transcript to a Run | 1 | sonnet | C `scripts/dev/shared_lookups.py`, C `tests/dev/test_shared_lookups.py` | `Run`, `Lookup`, `Outcomes`, `plan_identity`, `run_mode`, `line_keys`, `is_code_lookup`, `read_run` |
| V258-2 | Repeated share and pack re-read | 1 | opus | M `scripts/dev/shared_lookups.py`, C `tests/dev/test_shared_lookups_repeats.py` | `Repeat`, `repeats` |
| V258-3 | Lint failures, BLOCKED and fix rounds | 1 | opus | M `scripts/dev/shared_lookups.py`, C `tests/dev/test_shared_lookups_outcomes.py` | `count_outcomes`, `fix_round_tasks`; `read_run` fills `Run.outcomes` |
| V258-4 | Config roots and checkpointed loading | 1 | sonnet | M `scripts/dev/shared_lookups.py`, C `tests/dev/test_shared_lookups_cli.py` | `project_roots`, `load_runs` |
| V258-4b | Table, measures and CLI | 1 | sonnet | M `scripts/dev/shared_lookups.py`, C `tests/dev/test_shared_lookups_report.py` | `Row`, `table`, `main`; CLI `--root` (repeats) `--plan` (repeats) `--since --until --cache` |
| V258-5 | Record the baseline in the spec's `## Results` | 1 | sonnet | M `docs/superpowers/specs/2026-11-30-v258-shared-context-packs-design.md` | the recorded roots, window and command |
| V258-6 | Refs grammar | 2 | sonnet | C `scripts/dev/context_refs.py`, C `tests/dev/test_context_refs_grammar.py` | `RefsError`, `CodeItem`, `RefRow`, `Marks`, `parse_code_item`, `parse_refs`, `row_for`, `plan_marks`, `is_marked` |
| V258-7 | Safe paths | 2 | sonnet | M `scripts/dev/context_refs.py`, C `tests/dev/test_context_refs_paths.py` | `normalise_path`, `listed_files`, `safe_path`, `decode` |
| V258-8 | Python symbols and outline | 2 | sonnet | M `scripts/dev/context_refs.py`, C `tests/dev/test_context_refs_python.py` | `Span`, `Match`, `resolve_python`, `outline_python` |
| V258-9 | TS, JS and SCSS declarations | 2b | sonnet | M `scripts/dev/context_refs.py`, C `tests/dev/test_context_refs_web.py` | `resolve_web`, `resolve`, `outline` |
| V258-10 | Markdown sections, grammar and resolution checks | 2b | sonnet | M `scripts/dev/context_refs.py`, C `tests/dev/test_context_refs_checks.py` | `md_headings`, `md_section`, `brief_section`, `check_grammar`, `check_resolution` |
| V258-11 | The refs lint and `--resolve-refs` | 2b | sonnet | M `scripts/dev/plan_lint.py`, C `tests/dev/test_plan_lint_refs.py`, M `tests/dev/test_plan_lint.py` (v900 plan names move to v258) | `REFS_ABOVE`, `refs_problems`, `lint(any_file, resolve_refs)` |
| V258-12 | Excerpts, blob hash and long symbols | 3 | sonnet | C `scripts/dev/context_pack.py`, C `tests/dev/test_context_pack_excerpts.py` | `PackError`, `Excerpt`, `Resolution`, `blob_sha`, `extract`, `render_excerpt`, `pointer` |
| V258-13 | Plan loading | 3 | sonnet | M `scripts/dev/context_pack.py`, C `tests/dev/test_context_pack_task.py` | `Plan`, `load_plan`, `main_checkout` |
| V258-13b | The `task` command with its budget | 3 | sonnet | M `scripts/dev/context_pack.py`, M `tests/dev/test_context_pack_task.py` (created by V258-13) | `task_text`, `main` |
| V258-14 | The part pack's sections in order | 3 | sonnet | M `scripts/dev/context_pack.py`, C `tests/dev/test_context_pack_part.py` | `Section`, `part_sections` |
| V258-15 | Findings of other parts | 3b | sonnet | M `scripts/dev/context_pack.py`, C `tests/dev/test_context_pack_findings.py` | `Finding`, `parse_findings`, `other_findings`, `findings_sections` |
| V258-16 | Part budget, shrink order and the `part` command | 3b | sonnet | M `scripts/dev/context_pack.py`, C `tests/dev/test_context_pack_budget.py` | `part_text`; `main` gains `part` |
| V258-17 | Fence-aware slots, guard on Preflight alone | 4 | sonnet | M `scripts/dev/task_handoff.py`, C `tests/dev/test_task_handoff_slots.py` | `section_bounds`, `slot_open` |
| V258-18 | `Code starts at line <n>` in Environment | 4 | sonnet | M `scripts/dev/task_handoff.py`, M `tests/dev/test_task_handoff_slots.py` (created by V258-17), M `tests/scripts/test_task_handoff_render.py` | the Environment line `- Code starts at line <n>` |
| V258-19 | Code body from the `task` command | 4 | sonnet | M `scripts/dev/task_handoff.py`, C `tests/dev/test_task_handoff_code.py`, M `tests/scripts/test_task_handoff_render.py` | `CONTEXT_PACK`, `CTX_TIMEOUT_S`, `code_body` |
| V258-19b | Build the handoff with Code, print the fallback line | 4 | sonnet | M `scripts/dev/task_handoff.py`, M `tests/dev/test_task_handoff_code.py` (created by V258-19), M `tests/scripts/test_task_handoff_cli.py` | `Built`, `build_handoff` |
| V258-20 | AGENTS.md under its cap, pinned by a test | 5 | sonnet | M `AGENTS.md`, C `tests/dev/test_agents_md_size.py` | AGENTS.md at or under 31,500 bytes, leaving room for V258-22..26; the test pins 32,768 |
| V258-21 | Brief section headings, pinned | 5 | haiku | M `.claude/agents/plan-briefer.md`, M `.codex/agents/plan-briefer.toml`, C `tests/dev/test_context_wording.py` | headings `## 1. Files to change`, `## 2. Signatures`, `## 3. Excerpts`, `## 4. Test patterns`, `## 5. Symbols`, `## 6. Traps` |
| V258-22 | Index authors Context refs; controller runs `--resolve-refs` | 5 | sonnet | M `.claude/agents/plan-writer.md`, M `.codex/agents/plan-writer.toml`, M `docs/claude/document-conventions.md`, M `docs/claude/skills-tools.md`, M `AGENTS.md`, C `tests/dev/test_context_wording_refs.py` | refs grammar section in `document-conventions.md` |
| V258-23 | Part writers read packs and record findings | 5 | sonnet | M `.claude/agents/plan-writer.md`, M `.codex/agents/plan-writer.toml`, M `docs/claude/skills-tools.md`, M `AGENTS.md`, C `tests/dev/test_context_wording_writing.py` | — |
| V258-24 | Task brief, implementer and reviewer use the filled Code | 5 | sonnet | M `.claude/skills/task-brief/SKILL.md`, M `.claude/agents/task-implementer.md`, M `.claude/agents/task-reviewer.md`, M their `.agents/` and `.codex/` mirrors, M `docs/claude/skills-tools.md`, M `AGENTS.md`, M `tests/hooks/test_handoff_wiring.py`, C `tests/dev/test_context_wording_execution.py` | — |
| V258-25 | `/close-out` removes the plan's ctx folder | 5b | haiku | M `.claude/skills/close-out/SKILL.md`, M `.agents/skills/close-out/SKILL.md`, M `tests/dev/test_context_wording.py` (created by V258-21) | — |
| V258-26 | Full-suite wording follows CLAUDE.md (own commit, unrelated to packs) | 5b | haiku | M `.claude/skills/new-doc/SKILL.md`, M `.claude/skills/close-out/SKILL.md`, M their `.agents/` mirrors, M `AGENTS.md`, M `docs/claude/skills-tools.md`, M `docs/claude/document-lifecycle.md`, C `tests/dev/test_full_suite_wording.py` | — |

Task notes the writers must honour:

- **V258-1.** `agent_cost.Event` drops a string prompt, so the dispatch prompt is read from the raw first `user` line. Tool results join their call by `tool_use_id`.
- **V258-4.** Loading reads thousands of transcripts from a slow disk, so `--cache <dir>` stores each reduced `Run` as one JSON file the moment it is read, keyed by path, size and mtime; a restart skips them and a run prints percent progress to stderr. Line keys are short hashes, never transcript text. The cache key carries a format version. A run id seen under two roots counts once.
- **V258-5.** Roots, named in Results: `E:/Claude/claude-config/config-bo`, `config-meo`, `config-personal`, `config-work`. Window `--since 2026-11-01 --until 2026-11-30`, cache `.superpowers/shared-lookups/`. Results records the command, roots, window, run count, unparsed count and the table per agent and per mode, including measures A-D, and says the § Why figures are not the baseline. The unattributed share is stated. The task adds only `## Results`, directly before `## Panel review`.
- **V258-7.** Containment is checked after resolving symlinks; normalisation turns backslashes to `/` first, so `C:\x`, `\\host\x`, `/x` and `a\..\..\x` are all refused.
- **V258-10.** `brief_section` needs no word of the brief's other sections; a missing one returns None and the pack lists it under Unresolved.
- **V258-11.** `main` strips `--resolve-refs` wherever it stands, then requires exactly one file. The one-argument call and `__doc__.strip().splitlines()[3]` as the usage line keep working, and the usage line names the flag. A failed `context_refs` import is one problem line; every other check still runs (test by copying `plan_lint.py` alone to a temporary folder).
- **V258-13, V258-13b.** A malformed refs block is exit 2, with the first problem as the reason. `task` never reads the brief.
- **V258-14.** Order: Global Constraints; this part's ledger rows; ledger rows of their `needs:`; the named spec sections; the brief's Test patterns and Traps; Findings; Code; Unresolved; Over budget. A `<id>b` ledger row without its own refs row belongs to `<id>`'s part. Findings stays an empty slot until V258-15.
- **V258-17.** An unclosed fence or missing section makes `slot_open` False, so the guard refuses rather than overwrites.
- **V258-19, V258-19b.** The subprocess gets the plan's index (`plan_files(...)[0]`), the task id and `--root <worktree>`, run with `sys.executable`. Non-zero exit, crash, missing script, empty output and timeout all give the marker and a one-line reason. `build_handoff`'s only caller is `main`.
- **V258-20.** Nothing leaves AGENTS.md if `sync_codex._missing_mentions` or a test needs it; list each condensed passage in the commit body.
- **V258-23.** Wording only: pack first, spec/brief/index only for a named gap, batched lookups, the findings line and file, `## Handoff` still read, no-pack fallback, controller builds both packs of a pair before dispatch and logs `CTX-FALLBACK`. Its hunks stay separate from V258-22's by unchanged lines, in every shared file, so each reverts cleanly.
- **V258-24.** Same separation from V258-22 and V258-23 in `skills-tools.md` and `AGENTS.md`.
- **V258-25, V258-26.** Both skills are at 80 lines: pay for each added line by condensing. V258-26 also fixes AGENTS.md's "once a plan's final full-suite task is green" and `new-doc`'s gate; `close-out`'s description keeps its trigger meaning ("once every task is merged").

## Spec coverage

| Spec | Tasks |
|---|---|
| § 1 refs, lint | V258-6, V258-10, V258-11, V258-22 |
| § 2 scripts | V258-6..V258-10, V258-12..V258-16 |
| § 3 findings | V258-15, V258-23 |
| § 4 writing flow | V258-21, V258-22, V258-23 |
| § 5 execution flow | V258-17, V258-18, V258-19, V258-19b, V258-24 |
| § 6 measurement | V258-1..V258-4 |
| § Proof baseline | V258-5 |
| § Proof, two plans and reverts | `## Proof readback` below (after merge) |
| § 7 documents | V258-20..V258-26 |

## Proof readback

Not a task: it runs after merge, once the second plan that uses packs has been
written **and executed**. The controller of that plan's close-out does it.

1. Take the next two plans numbered above 258 whose index has `## Context refs` and whose parts were built with `context_pack.py part`. Write both bases and their first and last run dates in the spec's `## Results`.
2. Run the command V258-5 recorded with the same four config roots, the same cache folder, and `--since`/`--until` covering both plans. A config root added since is not summed.
3. Pass `--plan <base>` once per plan, so every row and measures A-D cover those two plans only. Record beside the baseline: A `mode=part` `lookups_per_run`; B the writers' `repeated_share` (with `pack_reread_share` and `doc_reads_per_run`); C writer lint failures and `BLOCKED:` per plan; D tasks with a fix round and implementer `BLOCKED:` per plan. Also record the number of `CTX-FALLBACK` lines for the two plans (grep them in `.superpowers/sdd/progress.md` in the main checkout) and findings lines per part (count them in `.superpowers/ctx/<base>/findings/` in the main checkout before `/close-out` removes the ctx folder).
4. Verdict: A passes at 25% or more below baseline; B passes lower; C and D pass when not higher. No second look at a missed target and no changed window.
5. **A or C fails → writing revert, one commit:** `git revert --no-commit` every commit carrying `[ctx-writing]`, newest first, run `sync_codex.py`, keep AGENTS.md under its cap, commit. Refs and their lint stay.
6. **D fails → execution revert, one commit:** `git revert --no-commit` every commit carrying `[ctx-execution]`, newest first; the slot matching and the Code line number stay.
7. **Both → also** revert every commit carrying `[ctx-refs]`, newest first, in the same way.
8. B alone failing reverts nothing; record it. Commit the Results either way and tell the partner the verdict.

## Review Focus

1. No path outside the checkout, denied or ignored can reach a pack (V258-7, V258-12).
2. A defect in `context_pack.py` cannot stop `task_handoff.py`, `agent_cost.py` or the other lint checks (V258-11, V258-19).
3. The baseline counts exactly what the readback will count (V258-1..V258-5).
4. A filled Preflight is never overwritten, whatever the task text or excerpts quote (V258-17).
5. The three tags hold only what their revert removes (V258-11, V258-19, V258-19b, V258-22..V258-24).

## Handoff

Controller decisions, 2026-11-30:

1. Order: `shared_lookups.py` and the recorded baseline come first. No agent, skill or docs wording changes before the baseline task is done. That task adds the spec's missing `## Results` section and names the config roots it summed.
2. New test files go in `tests/dev/` (suite dev-setup), because the tooling suite (`tests/scripts/`) is at 1196 of max 1200. Edits to existing tests there must not push it past the cap; never raise the limit.
3. AGENTS.md is 33,011 bytes against its stated 32 KiB cap and no test enforces it. The task that mirrors this work must leave AGENTS.md at or under 32,768 bytes by condensing redundant wording without dropping a rule.
4. `close-out` and `new-doc` SKILL.md are at exactly 80 lines: each added line is paid for by condensing, never by raising `MAX_SKILL_LINES`. CLAUDE.md is at 199 of under 200; do not add lines.
5. The new-doc/close-out full-suite wording fix is its own task and its own commit.
6. `plan_lint.main` accepts exactly one argument and reads its usage line from docstring line index 3; `--resolve-refs` must keep both the one-argument call and that usage line working.
7. The two-plan proof happens after merge: it has a recorded readback procedure above, not an implementation task.
8. Model is stamped per the rubric in `docs/claude/model-routing.md`. This plan (258) is exempt from the Context refs lint and needs no refs block.

Index author's choices, open to the controller:

- `lookups_per_run` (measure A) excludes document and pack reads, the stricter reading of § 6; they are reported beside it.
- Explicit denials for `.env*`, `data/`, `logs/` and the SSH script, because `.env.example` and `data/universe/*` are tracked and the spec requires them excluded.
- V258-3 adds lint-failure, `BLOCKED:` and fix-round counts to `shared_lookups.py`, because Proof C and D need a baseline by the same method.

Controller, after part 1 (2026-11-30):

- The writer's dry run (four roots, spec method, not the recorded baseline): A 18.8, B 37.0%, C 5.09 lint failures and 0.15 `BLOCKED:` per plan, D 2.00 fix-round tasks and 0.70 implementer `BLOCKED:` per plan. Lower than the § Why figures; the 4-8% saving estimate is therefore likely high.
- `--plan <base>` (repeatable) is added to V258-4b: the readback needs A-D for two plans only.
- V258-5 runs on 2026-12-01 or later, so the window's last day is complete.
- Part 2 passed 1500 lines, so the controller moved V258-9..V258-11, unchanged, to `_2b-refs-lint.md`.
- V258-9 resolves TS declarations only at the start of a line; a class written inline on one line (`ui/heat-grid.ts`, `ui/small-multiples.ts`) comes out Unresolved. Accepted: never a guess.
- The 5 symlink tests of V258-7 skip on Windows; CI must show them run, not skipped.
- Part 3: V258-13 was split (13b) and V258-15, V258-16 live in `_3b`. V258-19 depends on V258-13b. `context_pack.py` prints its reason on stderr as `context_pack: <reason>` (exits 2, 3) and excerpts on stdout as UTF-8 bytes.
- Part 4: V258-19 was split (19b); both carry `[ctx-execution]`, so that revert is three commits.
- V258-24: after its slot edits `/task-brief` updates `Code starts at line <n>` (spec § 5). "Change nothing else" and "exactly two things" get that one exception, test included.
- V258-19 also falls back on an unfenced `## ` line or an unclosed fence in the output. Accepted.
- V258-19b's end-to-end test has not been run against part 3's code; its implementer must see it pass, not skip.
- Plan complete (2026-11-30). `tests/scout/test_generator_roles.py` fails on main now (AGENTS.md over 32,768 bytes); V258-20 fixes it. Its edits are exact against e4703f5d: if AGENTS.md changed since, stop and re-derive them.
- V258-26 also covers the two "final full-suite task" lines in `skills-tools.md` and `document-lifecycle.md`. The controller added them after the writer's dry run, so they were not part of it.
- Not run by the writers: `complexity_gate.py` on any part, `test_doc_sections.py`, `test_rollback_docs.py`, the reverts of V258-19 and 19b.
- Implement: V258-5 (2026-12-01 or later) before any wording task.
