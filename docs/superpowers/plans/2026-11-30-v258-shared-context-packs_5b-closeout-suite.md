# v258 part 5b — `/close-out` and full-suite wording

**Spec:** [2026-11-30-v258-shared-context-packs-design.md](../specs/2026-11-30-v258-shared-context-packs-design.md)

Goal, constraints, contracts, parallelisation, commit tags and the ledger are in
the [index](2026-11-30-v258-shared-context-packs_0-index.md); how to make the
edits is at the top of [part 5](2026-11-30-v258-shared-context-packs_5-wording.md).
Every command runs from the plan's worktree root.

# Phase 5 — wording, continued

### Task V258-25: `/close-out` removes the plan's ctx folder
**Model:** haiku — one sentence in a skill at its line cap, exact text given.

**Files:**
- Modify: `.claude/skills/close-out/SKILL.md`
- Modify: `.agents/skills/close-out/SKILL.md`
- Modify: `tests/dev/test_context_wording.py`

**Interfaces:**
- Consumes: `_text` and `ROOT` of `tests/dev/test_context_wording.py` (V258-21); `.superpowers/ctx/<plan base>/` under the main checkout (V258-16).
- Produces: nothing a later task consumes. V258-26 edits other lines of the same skill.

The skill is at exactly 80 lines, the cap `tests/hooks/test_skill_shape.py`
enforces. The two added lines are paid for in the same step: the `no-lift/`
paragraph shrinks from three lines to two, and the `implemented/` paragraph
gives the other. No rule leaves. The folder goes on either close: it only holds
packs and findings, which a rebuild makes again.

- [ ] **Step 1: Write the failing test**

Append to `tests/dev/test_context_wording.py`:

````python
CLOSE_OUT = ".claude/skills/close-out/SKILL.md"


def _step_7() -> str:
    body = _text(CLOSE_OUT).partition("## Step 7")[2].partition("## The gate")[0]
    return " ".join(body.split())


def test_close_out_removes_the_plan_s_ctx_folder_on_either_close():
    step = _step_7()
    assert "`.superpowers/ctx/<plan base>/`" in step
    assert "Either close" in step and "main checkout" in step


@pytest.mark.parametrize("rule", [
    "remove the worktree and its branch", "Never delete a branch containing `backup`",
    "`guardrails.py` denies it, and that deny is correct", "leave the worktree and branch",
    "only copy of that unmerged work", "the human partner's call", "not a default step",
])
def test_close_out_step_7_kept_its_rules(rule):
    assert rule in _step_7()
````

- [ ] **Step 2: Run it to make sure it fails**

```bash
python scripts/dev/testrun.py file tests/dev/test_context_wording.py
```

Expected: FAIL only on
`test_close_out_removes_the_plan_s_ctx_folder_on_either_close`; the rule tests
pass now and must keep passing.

- [ ] **Step 3: Edit the skill**

In `.claude/skills/close-out/SKILL.md`, replace:

````text
For an `implemented/` close: remove the worktree and its branch, per
`document-lifecycle.md`'s naming. Never delete a branch containing `backup`
— `guardrails.py` denies it, and that deny is correct.

For a `no-lift/` close: leave the worktree and branch in place. They are the
only copy of that unmerged work; deleting them is the human partner's call,
not a default step here.
````

with:

````text
For an `implemented/` close: remove the worktree and its branch, per
`document-lifecycle.md`'s naming. Never delete a branch containing `backup`
— `guardrails.py` denies it, and that deny is correct. For a `no-lift/` close:
leave the worktree and branch in place. They are the only copy of that unmerged
work; deleting them is the human partner's call, not a default step here.

Either close: delete `.superpowers/ctx/<plan base>/` in the main checkout.
````

Then regenerate the mirror:

```bash
python scripts/dev/sync_codex.py
```

Expected: `Codex mirror is current.`

- [ ] **Step 4: Run the tests**

```bash
python scripts/dev/testrun.py file tests/dev/test_context_wording.py
python scripts/dev/testrun.py file tests/hooks/test_skill_shape.py
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
python scripts/dev/testrun.py file tests/hooks/test_role_skills.py
python scripts/dev/testrun.py file tests/hooks/test_guide_closeout_rule.py
python scripts/dev/testrun.py file tests/hooks/test_skill_citations.py
python scripts/dev/complexity_gate.py
```

Expected: each passes, `0 failed`; the gate exits 0; the skill has 80 lines.

- [ ] **Step 5: Commit**

```bash
git add .claude/skills/close-out/SKILL.md .agents/skills/close-out/SKILL.md tests/dev/test_context_wording.py
git commit -m "docs(v258): close-out removes the plan's context pack folder"
```

### Task V258-26: Full-suite wording follows CLAUDE.md (own commit, unrelated to packs)
**Model:** haiku — exact replacements, no judgement.

**Files:**
- Modify: `.claude/skills/new-doc/SKILL.md`
- Modify: `.agents/skills/new-doc/SKILL.md`
- Modify: `.claude/skills/close-out/SKILL.md`
- Modify: `.agents/skills/close-out/SKILL.md`
- Modify: `AGENTS.md`
- Modify: `docs/claude/skills-tools.md`
- Modify: `docs/claude/document-lifecycle.md`
- Create: `tests/dev/test_full_suite_wording.py`

**Interfaces:**
- Consumes: the `close-out` skill at 80 lines after V258-25.
- Produces: nothing a later task consumes.

`CLAUDE.md` says that no plan and no merge runs the full suite locally; CI does,
and Claude watches the run after the push. `new-doc`'s gate and `close-out`'s
description still assume a full-suite task, and `AGENTS.md` says so in four
places. The two skills are always loaded with these words, so a session
following them adds a task the conventions forbid. Both skills stay at 80 lines.

- [ ] **Step 1: Write the failing test**

Create `tests/dev/test_full_suite_wording.py`:

````python
"""No skill asks a plan for a full-suite run: CI does it (CLAUDE.md, v258)."""
from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CLOSE_OUT = ".claude/skills/close-out/SKILL.md"
NEW_DOC = ".claude/skills/new-doc/SKILL.md"


def _flat(rel: str) -> str:
    return " ".join((ROOT / rel).read_text(encoding="utf-8").split())


@pytest.mark.parametrize("rel, gone", [
    (NEW_DOC, "ends with a single full-suite"),
    (CLOSE_OUT, "the full-suite run"),
    ("AGENTS.md", "final full-suite task"),
    ("AGENTS.md", "once as final verification of an entire plan"),
    ("AGENTS.md", "it ran once, before the merge"),
    ("AGENTS.md", "once as the final verification"),
    ("docs/claude/skills-tools.md", "final full-suite task"),
    ("docs/claude/document-lifecycle.md", "final full-suite task"),
])
def test_nothing_asks_a_plan_for_a_full_suite(rel, gone):
    assert gone not in _flat(rel)


@pytest.mark.parametrize("rel, rule", [
    (NEW_DOC, "no task of a plan schedules a full-suite run (CI runs it)"),
    (CLOSE_OUT, "Run as /close-out, or by Claude itself once every task of a plan is merged"),
    (CLOSE_OUT, "no full-suite run happens after a clean merge"),
    ("AGENTS.md", "`close-out` once every task of a plan is merged"),
    ("AGENTS.md", "A plan never runs the full suite; CI does"),
    ("AGENTS.md", "`npm test -- --include <spec>` per task"),
    ("AGENTS.md", "A full run to chase an observed failure is debugging"),
    ("AGENTS.md", "No full suite before or after merging"),
])
def test_the_rule_is_stated(rel, rule):
    assert rule in _flat(rel)


@pytest.mark.parametrize("rel", [NEW_DOC, CLOSE_OUT])
def test_the_codex_copy_says_the_same(rel):
    copy = _flat(rel.replace(".claude/", ".agents/"))
    assert "ends with a single full-suite" not in copy and "the full-suite run)" not in copy
````

- [ ] **Step 2: Run it to make sure it fails**

```bash
python scripts/dev/testrun.py file tests/dev/test_full_suite_wording.py
```

Expected: FAIL on all eight old phrases and on the rules not stated yet.

- [ ] **Step 3: Edit the two skills**

In `.claude/skills/new-doc/SKILL.md`, replace:

````text
same minute as the commit, and the plan ends with a single full-suite
verification task.
````

with:

````text
same minute as the commit, and no task of a plan schedules a full-suite
run (CI runs it).
````

In `.claude/skills/close-out/SKILL.md`, replace:

````text
 and remove its worktree. Run as /close-out, or by Claude itself once a plan's final task (the full-suite run) is green and its results are recorded."
````

with:

````text
 and remove its worktree. Run as /close-out, or by Claude itself once every task of a plan is merged and its results are recorded."
````

- [ ] **Step 4: Edit `AGENTS.md`**

In `AGENTS.md`, replace:

````text
`close-out` once a plan's final full-suite task is green, `replicate-prod-db`
````

with:

````text
`close-out` once every task of a plan is merged, `replicate-prod-db`
````

In `AGENTS.md`, replace:

````text
- `full` once as final verification of an entire plan; not again after a clean
  merge unless conflicts were resolved.
- Same cadence for the frontend: `npm test -- --include <spec>` per task, a bare
  `cd frontend && npm test` once as the final verification if the plan touches
  `frontend/`. A full run to chase an observed failure is debugging, not a second
  verification.
````

with:

````text
- `full` is CI's job, as is a bare `npm test`; frontend: `npm test -- --include
  <spec>` per task. A full run to chase an observed failure is debugging, not a
  plan step.
````

In `AGENTS.md`, replace:

````text
files widens to `testrun.py changed`. **No full suite after merging back to
`main`**: it ran once, before the merge.
````

with:

````text
files widens to `testrun.py changed`. **No full suite before or after merging
to `main`**: CI runs it.
````

In `docs/claude/skills-tools.md`, replace:

````text
numbered spec or plan, `close-out` once a plan's final full-suite task is
green and its results are recorded,
````

with:

````text
numbered spec or plan, `close-out` once every task of a plan is merged and
its results are recorded,
````

In `docs/claude/document-lifecycle.md`, replace:

````text
is merged to `main` (final full-suite task green, results recorded), run
````

with:

````text
is merged to `main` (results recorded), run
````

Then regenerate the mirror:

```bash
python scripts/dev/sync_codex.py
```

Expected: `Codex mirror is current.`

- [ ] **Step 5: Run the tests**

```bash
python scripts/dev/testrun.py file tests/dev/test_full_suite_wording.py
python scripts/dev/testrun.py file tests/dev/test_agents_md_size.py
python scripts/dev/testrun.py file tests/hooks/test_skill_shape.py
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
python scripts/dev/testrun.py file tests/hooks/test_handoff_wiring.py
python scripts/dev/testrun.py file tests/scout/test_generator_roles.py
python scripts/dev/complexity_gate.py
python scripts/dev/sync_codex.py --check
```

Expected: each passes, `0 failed`; the gate exits 0; `Codex mirror is current.`;
both skills have 80 lines and `AGENTS.md` is 31,707 LF bytes.

- [ ] **Step 6: Commit**

```bash
git add .claude/skills/new-doc/SKILL.md .agents/skills/new-doc/SKILL.md .claude/skills/close-out/SKILL.md .agents/skills/close-out/SKILL.md AGENTS.md docs/claude/skills-tools.md docs/claude/document-lifecycle.md tests/dev/test_full_suite_wording.py
git commit -m "docs(skills): no plan schedules a full suite, as CLAUDE.md says"
```
