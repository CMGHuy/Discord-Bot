# v277 — Trading desk, release 2, part 9: row motion removed, cue vocabulary, steady cues

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§2.4 Tables, §2.6 Motion, Testing and acceptance; "Brief-time corrections, release 2", corrections 7 and 8, win over §2)
**Index:** [2026-12-16-v277-trading-desk-2-controls_0-index.md](2026-12-16-v277-trading-desk-2-controls_0-index.md): Global Constraints, Parallelisation, the task ledger and the Handoff bind every task below.

This part finishes the row-level motion cut and turns the attention cue into something that stays still. First the
table's row insert and leave motion goes, with its module, its shared page contract, its keyframes and the layout
audit's last in-page case: the table and its callers (V277-46), then the keyframes and the audit case (V277-46b). Then the cue vocabulary is worded: "Stop hit", "Gapped past stop, −1.2R",
"Old price, 5m" in place of `STOP`, `GAP −1.2R`, `STALE 5m` (V277-47). Last, the halo goes in four steps, each green
on its own: the chart's latest-point halo (V277-48), the row halo's queue and timers, keeping the "N new ↓" off-screen
count (V277-48b), the steady look itself: a 3px edge on the row's first cell, the label with a warning glyph for near
stop and an old price, no dimming, a selected row told apart from a cued one (V277-48c), and finally the halo CSS, its
keyframes and `--dur-glow` (V277-48d).

The cue kinds, their priority, the seen-store and the announcements in `ui/attention/attention.ts` do not change.

Every frontend command runs from the repository root of the release-2 worktree (never `cd frontend`):
`node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include <spec path relative to frontend/>`.

# Phase 20: Row insert and leave motion removed

### Task V277-46: Row insert and leave motion removed from the table and its callers

**Model:** sonnet — one input and its plumbing leave `DataTable`, a module and a shared contract are deleted, six bindings and the gallery demo's words follow; every edit is named below.

**Files:**
- Modify: `frontend/src/app/ui/data-table/data-table.ts`, `frontend/src/app/ui/data-table/data-table.spec.ts`
- Delete: `frontend/src/app/ui/data-table/row-motion.ts`, `frontend/src/app/ui/data-table/row-motion.spec.ts`,
  `frontend/src/testing/row-motion.contract.ts`
- Modify (one binding each, under `frontend/src/app/workspaces/`): `dashboard/positions-table.ts`, `risk/risk.ts`,
  `trades/trades.ts`, `watchlist/watchlist.ts`, `watchlist/ticker-detail.ts`, `gallery/gallery.ts`
- Modify (their row-motion tests go): `dashboard/positions-table.spec.ts`, `risk/risk.spec.ts`, `trades/trades.spec.ts`,
  `watchlist/watchlist.spec.ts`, `watchlist/ticker-detail.spec.ts`, `gallery/gallery.spec.ts`
- Modify (outside the ledger row, reported): `tests/.audit-keep.toml` (two `[keep]` keys name tests this task deletes)

**Interfaces:**
- Consumes (V277-44): the gallery demo's tab paragraphs and its rewritten tab test. (V277-41) `positions-table.ts`,
  `risk.ts`, `ticker-detail.ts`, `watchlist.ts` bind `[emptyState]` with a `reason`.
- Produces: `DataTable` without `rowMotion`, `onRowEnter`, `onRowLeave`, `rowDiff`, `leavingCount`, `played`,
  `firstPlay`, `foldingCount`, `leaveFolds`, `sameKeySet`, `shownKeys` and the `MotionService` injection; no
  `(animate.enter)` / `(animate.leave)` binding in its template; `fillerRows` counts only the shown rows. No
  component binds `rowMotion`. The row keyframes and their CSS are still declared, read by nothing (V277-46b deletes them).

(Split from V277-46 for the 20 KB cap; V277-46b deletes the keyframes, their gates and the audit's row case.)
§2.6 removes "row insert and leave motion … with their directives, tokens, keyframes and tests". A row that arrives
or leaves now appears or goes at once; the cue (V277-48c) and the price flash still mark what changed.

- [ ] **Step 1: Write the failing tests**

`frontend/src/app/ui/data-table/data-table.spec.ts`: delete, from the comment `/* Spec v256 §1 "List insert" /
"List remove", §2, D3; …` to the end of `describe('DataTable rowMotion (v256 §1)', …)`, the constants `AMD` and
`TSLA`, the component `MotionHost`, the interface `RowMotionHooks` and the whole describe (its last test is
`'binds the hooks on the row, its expansion and the compact card'`). In their place add:

```ts
/* v277 §2.6: a row that arrives or leaves appears or goes at once; the table moves nothing. */
@Component({
  imports: [DataTable],
  template: `<sb-data-table [rows]="rows()" [columns]="columns" [visible]="['ticker', 'pnl']" [rowKey]="rowKey"
    [pagination]="pagination" [cardsAt]="false" />`,
})
class RowsHost {
  readonly rows = signal<Row[]>(ROWS);
  readonly pagination: PageSpec = { total: 3, page: 1, perPage: 4 };
  readonly columns: ColumnDef<Row>[] = [
    { key: 'ticker', header: 'Ticker', value: (row) => row.ticker },
    { key: 'pnl', header: 'P&L %', value: (row) => row.pnl, numeric: true },
  ];
  readonly rowKey = (row: Row) => row.id;
}

describe('no row motion (v277 §2.6)', () => {
  it('declares no rowMotion input, no enter or leave hook and no row-motion module', () => {
    const source = readFileSync(join(process.cwd(), 'src/app/ui/data-table/data-table.ts'), 'utf8');
    expect(source).not.toMatch(/rowMotion|onRowEnter|onRowLeave|animate\.(?:enter|leave)|row-motion|leavingCount/);
    expect(existsSync(join(process.cwd(), 'src/app/ui/data-table/row-motion.ts'))).toBe(false);
    expect(existsSync(join(process.cwd(), 'src/testing/row-motion.contract.ts'))).toBe(false);
  });

  it('adds and drops a row at once, and the filler rows follow the rows shown', () => {
    TestBed.configureTestingModule({ animationsEnabled: true, providers: [provideZonelessChangeDetection(), provideMotion(true)] });
    const fixture = TestBed.createComponent(RowsHost);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const tickers = () => [...el.querySelectorAll('tbody tr.row')].map((tr) => tr.querySelector('td')!.textContent!.trim());
    const fillers = () => el.querySelectorAll('tbody tr.filler').length;
    expect([tickers(), fillers()]).toEqual([['AAPL', 'MSFT', 'NVDA'], 1]);
    fixture.componentInstance.rows.set([ROWS[0], ROWS[2]]);
    fixture.detectChanges();
    expect([tickers(), fillers()]).toEqual([['AAPL', 'NVDA'], 2]);
    fixture.componentInstance.rows.set([{ id: 'd', ticker: 'AMD', pnl: 1.1, held: '2d' }, ROWS[0], ROWS[2]]);
    fixture.detectChanges();
    expect([tickers(), fillers()]).toEqual([['AMD', 'AAPL', 'NVDA'], 1]);
    expect(el.querySelector('[class*="row-enter"], [class*="row-leave"], [class*="row-fold"]')).toBeNull();
  });
});
```

In the imports at the top: `import { readFileSync } from 'node:fs';` becomes `import { existsSync, readFileSync } from 'node:fs';`;
delete `type AnimationCallbackEvent,` from the `@angular/core` import, the line `import { ROW_ENTER_MS } from './row-motion';`
and the line `import { EXIT_FALLBACK_MS } from '../motion/exit';` (only the deleted describe read them; `viewChild`,
`TemplateRef`, `By` and `provideMotion` stay, other describes use them).

`frontend/src/app/workspaces/gallery/gallery.spec.ts`:

- Delete `import { EXIT_FALLBACK_MS } from '../../ui/motion/exit';`.
- In `describe('the gallery motion demo (v256 §1)', …)`: the comment above it becomes
  `/* v277 §2.6: the gallery's row demo; rows appear and leave at once, and the tab body swaps in place. */`, the
  describe is renamed `'the gallery row and tab demo (v277 §2.6)'`, `shown` becomes
  `const shown = () => [...demo().querySelectorAll('tbody tr.row, li.compact-row')].map((row) => row.querySelector('td, .compact-cell')!.textContent!.trim());`,
  and the four row tests become:

```ts
  it('shows the two labelled buttons and three seeded rows', () => {
    expect(button('add-row').textContent!.trim()).toBe('Add row');
    expect(button('remove-row').textContent!.trim()).toBe('Remove row');
    expect(shown()).toEqual(['AAPL', 'MSFT', 'NVDA']);
  });

  it('puts a new row on top at once, with nothing moving', () => {
    button('add-row').click();
    settle();
    expect(shown()).toEqual(['AMD', 'AAPL', 'MSFT', 'NVDA']);
    expect(demo().querySelector('[class*="row-enter"], [class*="row-leave"], [class*="row-fold"]')).toBeNull();
  });

  it('drops the top row at once', () => {
    button('remove-row').click();
    settle();
    expect(shown()).toEqual(['MSFT', 'NVDA']);
    expect(demo().textContent).not.toContain('AAPL');
  });

  it('keeps the last row', () => {
    button('remove-row').click();
    settle();
    button('remove-row').click();
    settle();
    expect(shown()).toEqual(['NVDA']);
    expect(button('remove-row').disabled).toBe(true);
  });
```

  (the tab test V277-44 rewrote stays).
- Replace the comment `/* Spec v256 §1; index Handoff 5, Review Focus 1: … */` and `describe('row motion call sites (v256 §1)', …)` with:

```ts
/* v277 §2.6: no table opts into row motion any more; the input is gone. */
describe('no row motion call site (v277 §2.6)', () => {
  it('binds rowMotion nowhere', () => {
    expect(callSites().filter(({ source }) => source.includes('rowMotion')).map(({ name }) => name)).toEqual([]);
  });
});
```

The five page specs lose their contract (nothing replaces it: the gates above cover every page):

- `dashboard/positions-table.spec.ts`: delete `import { describeRowMotionContract } from '../../../testing/row-motion.contract';`,
  the comment `/* Spec v256 §1 "List insert" / "List remove": a live table opts in. */` and the
  `describeRowMotionContract('positions table', () => ({ … }));` call.
- `risk/risk.spec.ts`, `trades/trades.spec.ts`, `watchlist/watchlist.spec.ts`: the same three deletions
  (`'Risk'`, `'Trades'`, `'Watchlist'`).
- `watchlist/ticker-detail.spec.ts`: delete the comment and `describe('TickerDetail row motion (v256 §1)', …)`; it was
  the file's only reader of `readFileSync` and `join`, so delete `import { readFileSync } from 'node:fs';` and
  `import { join } from 'node:path';` too (confirm with `git grep -n "readFileSync\|join(" -- <file>` first).

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/data-table/data-table.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts`
Expected: FAIL — `data-table.ts` still has `rowMotion` and the hooks, `row-motion.ts` and the contract exist, six
components bind `[rowMotion]`.

- [ ] **Step 3: Strip the table and its callers**

`git rm frontend/src/app/ui/data-table/row-motion.ts frontend/src/app/ui/data-table/row-motion.spec.ts frontend/src/testing/row-motion.contract.ts`

`frontend/src/app/ui/data-table/data-table.ts`:

- Imports: delete `type AnimationCallbackEvent,` and `untracked,` from the `@angular/core` import (`linkedSignal`
  stays: `detailHeading` uses it), `import { MotionService } from '../motion/motion.service';` and
  `import { EMPTY_ROW_DIFF, RowMotionDiff, playRowEnter, playRowLeave, rowMotionDiff } from './row-motion';`.
- Delete the module function `sameKeySet` with its doc comment.
- Template: on `<li class="compact-row" …>`, `<tr class="row" …>` and `<tr class="expansion row-detail" …>` delete the
  attributes `(animate.enter)="onRowEnter($event, row)"` and `(animate.leave)="onRowLeave($event, row)"`
  (`(animate.leave)="onRowLeave($event, row, false)"` on the expansion). The row tag then ends
  `[attr.aria-selected]="gridSelection() ? isSelected(row) : null" (click)="activate(row, $event)">`.
- Class body: delete from the doc comment `/** v256 §1 list insert and remove, opt-in for tables …` through the end of
  `leaveFolds` — `rowMotion`, `motion`, `shownKeys`, `rowDiff`, `leavingCount` (with its comment), `played`,
  `onRowEnter`, `firstPlay`, `foldingCount`, `onRowLeave`, `leaveFolds` — leaving `onPage` next.
- `fillerRows` becomes:

```ts
  protected readonly fillerRows = computed<number[]>(() => {
    const page = this.activePagination();
    if (!this.fillPage() || !page || page.perPage <= 0) return [];
    const missing = page.perPage - this.shownRows().length;
    return missing > 0 ? Array.from({ length: missing }, (_, i) => i) : [];
  });
```

Then `git grep -n "untracked\|MotionService\|this\.motion" -- frontend/src/app/ui/data-table/data-table.ts` prints nothing.

In each of `dashboard/positions-table.ts`, `risk/risk.ts`, `trades/trades.ts`, `watchlist/watchlist.ts`,
`watchlist/ticker-detail.ts` and `gallery/gallery.ts` delete the line `[rowMotion]="true"` from the `<sb-data-table>` tag.

`gallery/gallery.ts`, the demo: the HTML comment above it becomes
`<!-- -- v277 §2.6: rows and tabs change in place; the ids stay for the demo's spec. -------- -->`, the section head
`[heading]="'Row and tab motion (v256)'"` becomes `[heading]="'Rows and tabs (v277)'"`, the panel heading
`"Rows enter and leave -- spec v256 §1"` becomes `"Rows appear and leave at once -- spec v277 §2.6"` (`id="motion-demo"`
stays: the audit test still checks it until V277-46b), and its help paragraph becomes:

```html
      <p class="section-help">
        A new row appears on top and a removed row goes, at once: nothing slides, sweeps or folds.
        The row's cue and the price flash say what changed.
      </p>
```

The doc comment on `demoRows` becomes `/** v277 §2.6 demo: rows that appear on top and leave from the top. */` and the
one on `removeDemoRow` becomes `/** The top row leaves; the last row stays. */`.

`tests/.audit-keep.toml`: delete the two `[keep]` lines whose keys begin
`"frontend/src/app/ui/data-table/row-motion.spec.ts::` and
`"frontend/src/app/workspaces/watchlist/ticker-detail.spec.ts::TickerDetail row motion (v256 §1) > `.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/data-table/data-table.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/workspaces/dashboard/positions-table.spec.ts --include src/app/workspaces/risk/risk.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/watchlist/watchlist.spec.ts --include src/app/workspaces/watchlist/ticker-detail.spec.ts --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/ui/motion-css.spec.ts`
Then: `python -m pytest tests/dev/test_audit_protect.py -q`
Expected: PASS, 0 failed (`motion-css.spec.ts` still passes: the row CSS is still declared). `git grep -n "rowMotion\|row-motion\|playRowEnter\|playRowLeave\|onRowEnter\|onRowLeave" -- frontend/src`
prints only the gate patterns of Step 1. `git grep -nP "\x08" -- frontend/src frontend/scripts` prints nothing.

- [ ] **Step 5: Look at it**

At 1440 and 390 on `/ui`, press Add row and Remove row in "Rows appear and leave at once": the row appears and goes
in one frame, the rows below jump into place, the filler rows keep the table's height. On Trades, a refresh that adds a
row shows it at once.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/data-table/data-table.ts frontend/src/app/ui/data-table/data-table.spec.ts \
  frontend/src/app/workspaces/dashboard/positions-table.ts frontend/src/app/workspaces/dashboard/positions-table.spec.ts \
  frontend/src/app/workspaces/risk/risk.ts frontend/src/app/workspaces/risk/risk.spec.ts \
  frontend/src/app/workspaces/trades/trades.ts frontend/src/app/workspaces/trades/trades.spec.ts \
  frontend/src/app/workspaces/watchlist/watchlist.ts frontend/src/app/workspaces/watchlist/watchlist.spec.ts \
  frontend/src/app/workspaces/watchlist/ticker-detail.ts frontend/src/app/workspaces/watchlist/ticker-detail.spec.ts \
  frontend/src/app/workspaces/gallery/gallery.ts frontend/src/app/workspaces/gallery/gallery.spec.ts tests/.audit-keep.toml
git commit -m "feat(ui): table rows appear and leave at once; rowMotion and its module deleted (v277 V277-46)"
```

(`git rm` in Step 3 already staged the three deleted files.)

### Task V277-46b: Row keyframes and the audit's row case deleted

**Model:** haiku — three keyframes and their rules leave the motion home, their gates are rewritten to "none", and the audit's last in-page case goes; every edit is a named deletion below.

**Files:**
- Modify: `frontend/src/styles/_motion.scss`, `frontend/src/app/ui/motion-css.spec.ts`
- Modify: `frontend/scripts/layout-audit-lib.mjs`, `frontend/scripts/layout-audit.mjs`, `frontend/scripts/layout-audit-lib.test.mjs`
- Modify (outside the ledger row, reported): `tests/.audit-keep.toml` (one `[keep]` key names a test this task deletes)

**Interfaces:**
- Consumes (V277-46): no component binds `rowMotion`; `row-motion.ts` is gone. (V277-45b) `MID_MOTION_CASES` =
  `row-insert` alone; `MOTION_STARTS` = `{ 'row-insert': … }`; `layout-audit-lib.test.mjs` tests
  `'MID_MOTION_CASES: row insert alone, frozen'` and `'rows insert on /ui'`. (V277-44)
  `'the hook the driver clicks exists: the gallery demo button'`.
- Produces: no `sb-row-in`, `sb-row-tint`, `sb-row-out` keyframe and no `.row-enter`, `.row-leave`, `.row-fold*` rule;
  `motion-css.spec.ts` without `COLLAPSE_KEYFRAMES` and with `describe('no row motion (v277 §2.6)')`;
  `MID_MOTION_CASES` is `Object.freeze([])` and `MOTION_STARTS` `Object.freeze({})` until V277-51 fills both.

(Split from V277-46 for the 20 KB cap.) `layout-audit-lib.test.mjs` fails a held keyframe `_motion.scss` no longer
declares, so the audit's `row-insert` case leaves with `sb-row-in` (index Handoff, part 8 writer).

- [ ] **Step 1: Write the failing tests**

`frontend/src/app/ui/motion-css.spec.ts`:

- In `KEYFRAMES` delete the comment `// v256 §1: list insert and remove` and the line `'sb-row-in', 'sb-row-tint', 'sb-row-out',`.
- Delete `/** v256: sb-row-out folds a leaving sb-data-table row (index Handoff 1, 7). */` and
  `const COLLAPSE_KEYFRAMES = ['sb-row-out'];`; `NEW_KEYFRAMES` becomes
  `const NEW_KEYFRAMES = KEYFRAMES.slice(KEYFRAMES.indexOf('sb-fade-in')).filter((name) => !GLOW_KEYFRAMES.includes(name));`.
- In `describe('attention cues and the named exceptions (v253 §2.3)', …)` the test
  `'animates box-shadow only in the halo keyframes and grid-template-rows only in the collapse ones'` becomes:

```ts
  it('animates box-shadow only in the halo keyframes and grid-template-rows in none (v277 §2.6)', () => {
    expect(animating('box-shadow').sort()).toEqual(GLOW_KEYFRAMES);
    expect(animating('grid-template-rows')).toEqual([]);
  });
```

- Replace the comment `/* Spec v256 §1 "List insert" and "List remove", §2; index Handoff 1 and 7. … */`, the
  constants `ROW_IN`, `ROW_TINT`, `ROW_OUT` and the whole `describe('row motion (v256 §1)', …)` (with whatever rows of
  its `it.each` earlier tasks left) with:

```ts
/* v277 §2.6: rows appear and leave at once; no slide, tint sweep or fold. */
describe('no row motion (v277 §2.6)', () => {
  it('declares no row keyframe and no row-motion class', () => {
    const names = keyframeList(MOTION).map(([name]) => name);
    expect(names.filter((name) => /^sb-row-(?:in|tint|out)$/.test(name))).toEqual([]);
    expect(MOTION).not.toMatch(/row-(?:enter|leave|fold)/);
  });

  it('leaves no reader of the row motion anywhere', () => {
    const readers = allSources()
      .filter(({ source }) => /rowMotion|row-motion|playRow(?:Enter|Leave)|describeRowMotionContract|row-(?:enter|leave|fold)\b/.test(stripComments(source)))
      .map(({ name }) => name);
    expect(readers).toEqual([]);
  });
});
```

- In `describe('no will-change from v256 (spec v256 §1)', …)`, `V256_SELECTOR` loses `row-(?:enter|leave|fold)|`.

`frontend/scripts/layout-audit-lib.test.mjs`, in `describe('v256 mid-motion cases …')`:

- `'MID_MOTION_CASES: row insert alone, frozen'` becomes:

```js
  test('MID_MOTION_CASES: empty and frozen until the surviving motions are re-pointed (v277 §2.6)', () => {
    assert.deepEqual([...MID_MOTION_CASES], []);
    assert.ok(Object.isFrozen(MID_MOTION_CASES));
  });
```

- In `'each case holds the keyframe its motion runs'` the expected object becomes `{}`.
- Delete `test('rows insert on /ui', …)` and `test('the hook the driver clicks exists: the gallery demo button', …)`
  (no case clicks Add row now). `appDir` stays: `'every held animation is a keyframe defined in styles/_motion.scss'`
  reads it.
- `'motionCaseShot names one viewport shot per case, width and theme'` keeps both assertions: the helper still names
  shots for V277-51's cases, and `'row-insert'` there is only a sample id.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/motion-css.spec.ts`
Then: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: FAIL — `_motion.scss` still declares the three row keyframes and their rules; `MID_MOTION_CASES` still holds
`row-insert`.

- [ ] **Step 3: Delete the keyframes and their rules**

`frontend/src/styles/_motion.scss`: delete the comment `/* v256 §1 list insert and remove, for sb-data-table
[rowMotion] (V256-13). … */`, `@keyframes sb-row-in`, `sb-row-tint` and `sb-row-out`, and every rule after them up to
and including `li.att .row-fold-pad > .att-chip { … }`: `.row-enter`, the comment `/* v253's .att-halo:not(tr)
outranks .row-enter … */`, `li.row-enter.att-halo`, `.row-leave`, the comment `/* The halo and the table's .blink
pulse outrank … */`, `li.row-leave.att-halo`, `:root .row-enter.blink`, `:root .row-leave.blink`, the `!important`
comment with `:root sb-data-table tr.row-leave > td, :root sb-data-table li.row-leave { … }`, `.row-fold`,
`.row-leave .row-fold`, `.row-fold-inner`, `.row-fold-pad`.

In the reduced-motion block delete `:root .row-enter { … }`, `:root li.row-enter.att-halo { … }` and
`:root .row-enter.blink { … }`; in its header list delete the lines
` *   new table row (v256)     no slide; the mint tint stays (colour only)`,
` *   new card with a halo     the tint stays; v253's static ring replaces the halo` and
` *   leaving table row        no CSS line: V256-13 removes it at once, no fold`.
The plain `.blink` rule in `data-table.component.scss` keeps the earnings-week pulse until V277-49.

- [ ] **Step 4: The audit's row case**

`frontend/scripts/layout-audit-lib.mjs`: `MID_MOTION_CASES` becomes

```js
export const MID_MOTION_CASES = Object.freeze([]);
```

and its doc comment ends `… the CSS animation names held. Empty from v277 §2.6 (V277-46b) until V277-51 re-points it
at the motions that survive.`

`frontend/scripts/layout-audit.mjs`: `MOTION_STARTS` becomes `const MOTION_STARTS = Object.freeze({});` with the doc
comment `/** How each in-page case sets its motion going: none until V277-51 (v277 §2.6). */` (`gotoReady` stays for
those cases). In the header comment, the sentence from `Under --mid-transition the run also holds one in-page motion
per width` to `holding sb-row-in).` becomes
`Under --mid-transition the run also holds every in-page motion MID_MOTION_CASES lists, per width, after the routes`
/ `(none from v277 §2.6 until V277-51 re-points the list).`

`tests/.audit-keep.toml`: delete the `[keep]` line whose key begins
`"frontend/src/app/ui/motion-css.spec.ts::row motion (v256 §1) > `.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/motion-css.spec.ts --include src/app/ui/motion-home.spec.ts --include src/app/ui/data-table/data-table.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts`
Then: `node --test frontend/scripts/layout-audit-lib.test.mjs` and `python -m pytest tests/dev/test_audit_protect.py -q`
Expected: PASS, 0 failed. `git grep -n "sb-row-in\|sb-row-tint\|sb-row-out\|row-enter\|row-leave\|row-fold" -- frontend/src frontend/scripts`
prints only the gate patterns of Step 1 and V277-46's `data-table.spec.ts` / `gallery.spec.ts` gates.
`git grep -nP "\x08" -- frontend/src frontend/scripts` prints nothing.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/styles/_motion.scss frontend/src/app/ui/motion-css.spec.ts \
  frontend/scripts/layout-audit-lib.mjs frontend/scripts/layout-audit.mjs frontend/scripts/layout-audit-lib.test.mjs \
  tests/.audit-keep.toml
git commit -m "feat(ui): row keyframes and the audit's row-insert case deleted (v277 V277-46b)"
```

# Phase 21: The cue vocabulary in words

### Task V277-47: Cue vocabulary: worded labels

**Model:** sonnet — one constant renamed and reworded, one helper deleted for V277-32's, and every spec that pins the old upper-case chip text rewritten; every expected string is given.

**Files:**
- Modify: `frontend/src/app/ui/attention/attention.ts`, `frontend/src/app/ui/attention/attention.spec.ts`
- Modify: `frontend/src/app/shell/live/live-awaiting-section.ts`, `frontend/src/app/shell/live/live-awaiting-section.spec.ts`
- Modify (chip text pinned): `frontend/src/app/ui/data-table/data-table.spec.ts`,
  `frontend/src/app/workspaces/dashboard/positions-table.spec.ts`, `frontend/src/app/workspaces/trades/trades.spec.ts`,
  `frontend/src/app/workspaces/trades/trade-detail.spec.ts`
- Modify (outside the ledger row, reported: they read `CHIP_TEXT` or `staleChip`, or pin their words):
  `frontend/src/app/ui/attention/attention.directive.ts`, `frontend/src/app/ui/attention/attention.directive.spec.ts`,
  `frontend/src/app/ui/attention/row-cue.spec.ts`, `frontend/src/app/ui/chart/live-pill.ts`,
  `frontend/src/app/ui/chart/live-pill.spec.ts`, `frontend/src/app/ui/chart/trade-chart.spec.ts`
- Unchanged (ledger named it): `frontend/src/app/ui/attention/attention.service.ts` holds no words; its spec builds
  cues with `chip: kind` and asserts none.

**Interfaces:**
- Consumes (V277-32): `oldPriceLabel(ageS: number | null): string` ("Old price", "Old price, 12s | 5m | 2h"),
  `isOldPrice`, `stalePrice` exported from `attention.ts`; `attention.spec.ts` imports them.
- Produces: `export const CUE_LABEL: Readonly<Record<AttentionKind, string>>` = `new` "New", `filled` "Filled",
  `tp1` "Target 1 hit", `tp2` "Target 2 hit", `stop` "Stop hit", `gap` "Gapped past stop", `expired` "Expired",
  `near` "Near stop", `stale` "Old price" (replaces `CHIP_TEXT`). `AttentionCue.chip` holds the worded label; a gap
  with a realised R reads `Gapped past stop, <formatR(r)>` ("Gapped past stop, −1.4R"); a stale cue reads
  `oldPriceLabel(age)`. `staleChip` is deleted; the live pill's stale chip is `oldPriceLabel(ageS)`.
- Unchanged: kinds, `PERSISTENT_KINDS`, `ATTENTION_PRIORITY`, `seenKey`, every `announce` sentence, and `staleCue`'s
  regular-session gate (a v267 test pins it; the cell's off-hours old price is V277-33's, the cue stays a
  regular-session signal).

§2.6 and correction 8: the label is worded, never upper case, and keeps its figure ("Gapped past stop, −1.2R",
"Old price, 5m"). The label still sits in the ticker cell (`data-att-chip`); V277-48c styles it.

- [ ] **Step 1: Write the failing tests**

`frontend/src/app/ui/attention/attention.spec.ts`: add `CUE_LABEL` to the import from `'./attention'` (after
`ATTENTION_PRIORITY`). In `describe('the vocabulary (spec v253 §2.1, §2.2)', …)` add:

```ts
  it('words every label, none in capitals (v277 §2.6)', () => {
    expect(CUE_LABEL).toEqual({
      new: 'New', filled: 'Filled', tp1: 'Target 1 hit', tp2: 'Target 2 hit', stop: 'Stop hit',
      gap: 'Gapped past stop', expired: 'Expired', near: 'Near stop', stale: 'Old price',
    });
    expect(Object.values(CUE_LABEL).filter((label) => label === label.toUpperCase())).toEqual([]);
  });
```

Then rewrite every pinned chip string (the kinds, ids and announcements stay):

| Test | From | To |
|---|---|---|
| `'maps each lifecycle state to its kind and chip'` | `'NEW'`, `'FILLED'`, `'TP1'` (twice), `'TP2'`, `'EXPIRED'` | `'New'`, `'Filled'`, `'Target 1 hit'` (twice), `'Target 2 hit'`, `'Expired'` |
| `'speaks a cancelled plan … the chip stays EXPIRED'` | name `… the chip stays EXPIRED`; `toBe('EXPIRED')` | name `… the label stays Expired`; `toBe('Expired')` |
| `'reads every stopped reason as a stop …'` | `chip: 'STOP'` | `chip: 'Stop hit'` |
| `'names a gap with the realised R …'` | `chip: 'GAP −1.4R'` (twice) | `chip: 'Gapped past stop, −1.4R'` (twice) |
| `'shows at exactly 0.25R …'` | `chip: 'NEAR'` | `chip: 'Near stop'` |
| `'shows STALE at exactly the server limit while the market is open'` | that name; `chip: 'STALE 3m'` | `'shows "Old price" at exactly the server limit while the market is open'`; `chip: 'Old price, 3m'` |
| `'falls back to twice the page window …'` | `'STALE 30s'` | `'Old price, 30s'` |
| `'takes the server flag at any age, and writes hours'` | `'STALE 5s'`, `'STALE'`, `'STALE 2h'` | `'Old price, 5s'`, `'Old price'`, `'Old price, 2h'` |
| `'closed after TP1 on a stop: STOP rides the runner leg, …'` | name `STOP rides`; `chip: 'STOP'` | name `the stop label rides`; `chip: 'Stop hit'` |
| `'closed after TP1 on a gap through the stop: GAP with …'` | name `GAP with`; `chip: 'GAP −1.5R'` | name `the gap label with`; `chip: 'Gapped past stop, −1.5R'` |

and, after the gap test, add:

```ts
  it('words a gap without its R when the R cannot be measured', () => {
    expect(eventCue(closed('loss', 94.4, { entry: null }))).toMatchObject({
      kind: 'gap', chip: 'Gapped past stop', announce: 'AAPL gapped through stop', assertive: true,
    });
  });
```

`frontend/src/app/ui/attention/attention.directive.spec.ts`: the import names `CUE_LABEL` in place of `CHIP_TEXT`;
`const cue = …` builds `chip: CUE_LABEL[kind]`; in `'gives each kind its class, its resting look and its chip'`
`toBe(CHIP_TEXT[kind])` becomes `toBe(CUE_LABEL[kind])`; in `'rings a table row and puts the chip in its first cell'`
`[true, 'STOP']` becomes `[true, 'Stop hit']`; in `'draws a kind-only cue with its chip and no halo, and clears it'`
`'GAP'` becomes `'Gapped past stop'`; both `ChipCellHost` tests set `chip: 'Stop hit'`.

`frontend/src/app/ui/attention/row-cue.spec.ts`: `chip: 'STALE 2m'` becomes `chip: 'Old price, 2m'`.

`frontend/src/app/shell/live/live-awaiting-section.spec.ts`: the test
`'puts the NEW dot on the count while an alerted plan is unopened; opening the plan clears it'` is renamed
`'puts the New label on the count while an alerted plan is unopened; opening the plan clears it'`, and
`.toBe('NEW')` becomes `.toBe('New')`.

`frontend/src/app/ui/data-table/data-table.spec.ts`: `const STOP_A: AttentionCue = { kind: 'stop', id: 'a', chip: 'Stop hit', announce: null, assertive: true };`
and both `.toBe('STOP')` in `describe('DataTable rowAttention …')` become `.toBe('Stop hit')`.

`frontend/src/app/workspaces/dashboard/positions-table.spec.ts`: in `'rings an unseen fill and drops it once the fill is
seen (V253-14)'` (renamed `'cues an unseen fill with its label and drops it once the fill is seen (V253-14)'`)
`.toBe('FILLED')` becomes `.toBe('Filled')` and the `markSeen` cue's `chip: 'FILLED'` becomes `chip: 'Filled'`.

`frontend/src/app/workspaces/trades/trades.spec.ts`: in `'rings an unseen fill with its chip; …'` `.toBe('FILLED')`
becomes `.toBe('Filled')`.

`frontend/src/app/workspaces/trades/trade-detail.spec.ts`: in `'keeps the near-stop edge on the title while the
condition holds (V253-15)'` `.toBe('NEAR')` becomes `.toBe('Near stop')`.

`frontend/src/app/ui/chart/live-pill.spec.ts`: the import `import { staleChip } from '../attention/attention';` and
`describe('staleChip (exported from v253 attention)', …)` are deleted (`attention.spec.ts` covers `oldPriceLabel`);
`'STALE 2m'` becomes `'Old price, 2m'` and `'STALE 3m'` becomes `'Old price, 3m'` everywhere in the file, and the
aria-label expectation becomes `'Live price 151.02, Old price, 3m'`.

`frontend/src/app/ui/chart/trade-chart.spec.ts`: in `'turns stale as the clock moves, and CLOSED with the session'`
`.toBe('STALE 3m')` becomes `.toBe('Old price, 3m')` (`'CLOSED'` stays: the pill's session word is release 3's chart).

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/attention/attention.spec.ts --include src/app/ui/attention/attention.directive.spec.ts --include src/app/ui/chart/live-pill.spec.ts`
Expected: FAIL — `CUE_LABEL` is not exported; the cues still read `STOP`, `GAP −1.4R`, `STALE 3m`.

- [ ] **Step 3: Implement**

`frontend/src/app/ui/attention/attention.ts`: replace

```ts
/** D3: no cue is colour only. */
export const CHIP_TEXT: Readonly<Record<AttentionKind, string>> = {
  new: 'NEW', filled: 'FILLED', tp1: 'TP1', tp2: 'TP2', stop: 'STOP', gap: 'GAP', expired: 'EXPIRED', near: 'NEAR', stale: 'STALE',
};
```

with

```ts
/** D3: no cue is colour only. v277 §2.6: the label is worded, never in capitals, and keeps its figure. */
export const CUE_LABEL: Readonly<Record<AttentionKind, string>> = {
  new: 'New', filled: 'Filled', tp1: 'Target 1 hit', tp2: 'Target 2 hit', stop: 'Stop hit',
  gap: 'Gapped past stop', expired: 'Expired', near: 'Near stop', stale: 'Old price',
};
```

In `AttentionCue`, above `chip: string;` add
`/** The worded label (v277 §2.6): "Stop hit", "Gapped past stop, −1.2R", "Old price, 5m". */`.
`make` defaults to `chip: string = CUE_LABEL[kind]`. In `closedCue` the gap line becomes

```ts
  return make('gap', row, withR(`${row.ticker} gapped through stop`, r), withR(CUE_LABEL.gap, r));
```

The comment `/** What a cancelled plan's reason says to a screen reader; the chip stays EXPIRED (spec §2.1). */`
becomes `/** What a cancelled plan's reason says to a screen reader; the label stays Expired (spec §2.1). */`.
Delete `staleChip` whole; `staleCue` becomes

```ts
export function staleCue(row: TradeRow, status: MarketStatus | null, nowMs: number, windowS: number): AttentionCue | null {
  if (status?.session !== 'regular' || !openPriced(row) || !stalePrice(row, status, nowMs, windowS)) return null;
  return make('stale', row, null, oldPriceLabel(priceAgeS(row, nowMs)));
}
```

(`oldPriceLabel` is declared above it by V277-32.)

`frontend/src/app/ui/attention/attention.directive.ts`: the import names `CUE_LABEL` for `CHIP_TEXT`, and the
kind-only cue is `{ kind, id: '', chip: CUE_LABEL[kind], announce: null, assertive: false }`.

`frontend/src/app/shell/live/live-awaiting-section.ts`: the import names `CUE_LABEL` for `CHIP_TEXT`, and `alertCue`
returns `{ kind: 'new', id: planId, chip: CUE_LABEL.new, announce: null, assertive: false }`.

`frontend/src/app/ui/chart/live-pill.ts`: the import becomes
`import { oldPriceLabel, staleThresholdS } from '../attention/attention';` and `freshness`'s last line becomes
`return stale ? { state: 'stale', chip: oldPriceLabel(i.ageS) } : { state: 'live', chip: null };`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/attention/attention.spec.ts --include src/app/ui/attention/attention.directive.spec.ts --include src/app/ui/attention/attention.service.spec.ts --include src/app/ui/attention/row-cue.spec.ts --include src/app/shell/live/live-awaiting-section.spec.ts --include src/app/shell/attention-toasts.spec.ts --include src/app/ui/data-table/data-table.spec.ts --include src/app/workspaces/dashboard/positions-table.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/trades/trade-detail.spec.ts --include src/app/ui/chart/live-pill.spec.ts --include src/app/ui/chart/trade-chart.spec.ts`
Expected: PASS, 0 failed (drop an `--include` whose file does not exist). `git grep -n "CHIP_TEXT\|staleChip\|'STALE\|STALE [0-9]" -- frontend/src`
prints nothing. A failure elsewhere names a spec that pinned an upper-case chip: rewrite it to the `CUE_LABEL` words,
never skip it.

- [ ] **Step 5: Look at it**

At 1440 and 390, Trades and Dashboard with an unseen fill and a stopped trade: the ticker cell reads "Filled" and
"Stop hit" (a gap "Gapped past stop, −1.4R"); a stale price during the session reads "Old price, 5m"; a phone card shows
the label on its own line; the trade detail title of a near-stop trade reads "Near stop"; a chart's live pill on an
old price reads "Old price, 3m".

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/attention/attention.ts frontend/src/app/ui/attention/attention.spec.ts \
  frontend/src/app/ui/attention/attention.directive.ts frontend/src/app/ui/attention/attention.directive.spec.ts \
  frontend/src/app/ui/attention/row-cue.spec.ts frontend/src/app/shell/live/live-awaiting-section.ts \
  frontend/src/app/shell/live/live-awaiting-section.spec.ts frontend/src/app/ui/data-table/data-table.spec.ts \
  frontend/src/app/workspaces/dashboard/positions-table.spec.ts frontend/src/app/workspaces/trades/trades.spec.ts \
  frontend/src/app/workspaces/trades/trade-detail.spec.ts frontend/src/app/ui/chart/live-pill.ts \
  frontend/src/app/ui/chart/live-pill.spec.ts frontend/src/app/ui/chart/trade-chart.spec.ts
git commit -m "feat(ui): cue labels in words, Stop hit, Gapped past stop, Old price (v277 V277-47)"
```

# Phase 22: Steady cues

### Task V277-48: The chart's latest-point halo removed

**Model:** haiku — one input, its signal, timers, helper and template span leave `sb-time-series`, one binding and their tests follow; every edit is a named deletion below.

**Files:**
- Modify: `frontend/src/app/ui/chart/time-series.ts`, `frontend/src/app/ui/chart/time-series.spec.ts`,
  `frontend/src/app/ui/chart/time-series.component.scss`
- Modify (outside the ledger row, reported: the one caller and its pin): `frontend/src/app/workspaces/analytics/tabs/overview.ts`,
  `frontend/src/app/workspaces/analytics/tabs/overview.spec.ts`

**Interfaces:**
- Consumes: `time-series.ts` as on `main` plus release 1 (`HALO_MS` imported from `../attention/attention.directive`).
- Produces: `TimeSeries` without `haloLast`, `halo`, `haloing`, `haloTimer`, `placeHalo`, `startHalo`, `endHalo`,
  `arrived`, `drawn`, `drawnFormat` and the `MotionService` injection; no `.halo-point` element or rule; module
  helpers `lastPointMoved`, `sameRow` and `rowValue` deleted; no import of `attention.directive` from `ui/chart/`.
  V277-48b can then delete `HALO_MS`.

(Split from V277-48 for the 20 KB cap; V277-48b, 48c and 48d follow.) §2.6 removes the halo; correction 7 keeps
the chart's one-time draw-in, which this task does not touch.

- [ ] **Step 1: Write the failing tests**

`frontend/src/app/ui/chart/time-series.spec.ts`: delete `describe('lastPointMoved (v255 §2.1)', …)` and
`describe('sb-time-series halo on the latest point (v255 §2.1)', …)` whole; drop `lastPointMoved` from the
`'./time-series'` import and `Coordinate` from the `lightweight-charts` type import (only the halo tests used it). In
their place add:

```ts
/* v277 §2.6: a new latest point is drawn like any other; no halo marks it. */
describe('sb-time-series draws no halo (v277 §2.6)', () => {
  it('keeps no halo input, element or timer', () => {
    const source = readFileSync(join(process.cwd(), 'src/app/ui/chart/time-series.ts'), 'utf8');
    expect(source).not.toMatch(/halo|HALO_MS|lastPointMoved|attention\.directive/i);
    expect(readFileSync(join(process.cwd(), 'src/app/ui/chart/time-series.component.scss'), 'utf8')).not.toContain('halo');
  });

  it('adds a point to the curve with nothing drawn over it', () => {
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), provideMotion(true),
        { provide: THEME_STORAGE, useValue: { get: () => 'graphite', set: () => {} } }],
    });
    const fixture = TestBed.createComponent(TimeSeries);
    fixture.componentRef.setInput('kind', 'area');
    fixture.componentRef.setInput('points', EQUITY);
    fixture.componentRef.setInput('label', 'Equity curve');
    fixture.detectChanges();
    set(fixture, 'points', [...EQUITY, { time: '2026-10-06', value: 10 }]);
    expect(values(fixture).at(-1)).toBe(10);
    expect((fixture.nativeElement as HTMLElement).querySelector('.plot ~ *')).toBeNull();
  });
});
```

Add `import { readFileSync } from 'node:fs';` and `import { join } from 'node:path';` at the top if the file does
not import them yet. `values` is the file's existing helper that reads the series data (the `inside(fixture).series!.data()…`
arrow near the top); if it has another name, use that one.

`frontend/src/app/workspaces/analytics/tabs/overview.spec.ts`: `it('haloes the equity curve only, never the drawdown pane', …)` becomes:

```ts
  it('binds no halo on either chart (v277 §2.6)', () => {
    expect(readFileSync(join(process.cwd(), 'src/app/workspaces/analytics/tabs/overview.ts'), 'utf8')).not.toContain('haloLast');
    expect(timeSeries(render().fixture)).toHaveLength(2);
  });
```

(add the `node:fs` / `node:path` imports if the file lacks them).

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/chart/time-series.spec.ts --include src/app/workspaces/analytics/tabs/overview.spec.ts`
Expected: FAIL — `time-series.ts` still names the halo and imports `HALO_MS`; `overview.ts` binds `[haloLast]`.

- [ ] **Step 3: Implement**

`frontend/src/app/ui/chart/time-series.ts`:

- Delete `import { HALO_MS } from '../attention/attention.directive';` and
  `import { MotionService } from '../motion/motion.service';`; drop `signal` from the `@angular/core` import.
- Delete `rowValue`, `sameRow` and `export function lastPointMoved(…)` with its doc comment (they only fed the halo).
- The template becomes the plot alone:

```ts
  template: `<div class="plot" #plot [sbDrawIn]="drawKey()" drawShape="canvas" [drawReady]="points().length > 0"></div>`,
```

- In the class delete `/** v255 §2.1: v253's halo on the latest point when it changes. */` with `haloLast`, and the
  members `motion`, `halo`, `drawn`, `drawnFormat`, `haloing`, `haloTimer`, `placeHalo` (with its comment),
  `arrived`, `startHalo`, `endHalo`.
- In `build`, delete `this.chart.timeScale().subscribeVisibleLogicalRangeChange(this.placeHalo);`.
- `render` becomes:

```ts
  private render(data: Row[]): void {
    if (!this.chart || !this.series) return;
    this.series.setData(data);
    this.count = data.length;
    this.restyle();
    this.pendingFit = true;
    this.resize(this.height());
  }
```

- In `resize` delete `if (this.haloing) this.placeHalo();`; in `teardown` delete `clearTimeout(this.haloTimer);`
  and `this.haloing = false;`.

Then `git grep -n "halo\|HALO\|lastPointMoved\|this\.motion" -- frontend/src/app/ui/chart/time-series.ts` prints nothing.

`frontend/src/app/ui/chart/time-series.component.scss`: delete the comment
`/* v255 §2.1: the latest point; styles/_motion.scss owns the halo and its colour. */` and the `.halo-point { … }` rule.

`frontend/src/app/workspaces/analytics/tabs/overview.ts`: in the equity `<sb-time-series …>` delete
` [haloLast]="true"`, so the tag ends `[label]="equityLabel()" [sync]="timeSync" />`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/chart/time-series.spec.ts --include src/app/workspaces/analytics/tabs/overview.spec.ts --include src/app/ui/motion-home.spec.ts --include src/app/ui/motion/draw-in.spec.ts`
Expected: PASS, 0 failed. `git grep -n "haloLast\|halo-point\|lastPointMoved" -- frontend/src` prints only the gate
strings of Step 1. `git grep -nP "\x08" -- frontend/src frontend/scripts` prints nothing.

- [ ] **Step 5: Look at it**

At 1440 and 390 on Analytics → Overview, refresh after a trade closes: the equity curve gains its point with no ring
on it; the first load still draws the curve in once, left to right.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/chart/time-series.ts frontend/src/app/ui/chart/time-series.spec.ts \
  frontend/src/app/ui/chart/time-series.component.scss frontend/src/app/workspaces/analytics/tabs/overview.ts \
  frontend/src/app/workspaces/analytics/tabs/overview.spec.ts
git commit -m "feat(ui): the equity curve's latest point no longer haloes (v277 V277-48)"
```

### Task V277-48b: The row halo's queue and timers removed; the off-screen count kept

**Model:** sonnet — the directive loses its halo start, end and queue while keeping the "N new ↓" off-screen count on a simpler rule, and its spec is rewritten around steady cues and the motion-off cue test; the code is given.

**Files:**
- Modify: `frontend/src/app/ui/attention/attention.directive.ts`, `frontend/src/app/ui/attention/attention.directive.spec.ts`
- Delete: `frontend/src/app/ui/attention/halo-queue.ts`, `frontend/src/app/ui/attention/halo-queue.spec.ts`
- Modify: `frontend/src/app/ui/attention/attention.service.ts` (halo bookkeeping), `frontend/src/app/ui/attention/attention.service.spec.ts`
- Modify: `frontend/src/app/workspaces/trades/trades.memory.spec.ts`, `frontend/src/app/workspaces/trades/trade-detail.memory.spec.ts`
- Modify (outside the ledger row, reported: comments that still say "halo"): `frontend/src/app/ui/data-table/data-table.ts`,
  `frontend/src/app/workspaces/dashboard/positions-table.ts`, `frontend/src/app/workspaces/trades/trades.ts`,
  `frontend/src/app/shell/live/live-awaiting-section.ts`

**Interfaces:**
- Consumes (V277-47): `CUE_LABEL`, the directive's kind-only cue built from it, and the directive spec's `cue` helper.
  (V277-48) nothing imports `HALO_MS` outside the attention folder.
- Produces: `SbAttention` without `HALO_MS`, `haloing`, `timer`, `startHalo`, `endHalo`, `stopHalo`, `onEnd`; it
  never adds `att-halo`. `AttentionService` without `HaloQueue`, `halos`, `haloed`, `hasHaloed`, `requestHalo`,
  `releaseHalo`; with `hasNoticed(cue: AttentionCue): boolean` and `notice(key: string): void` (a page-load set keyed
  by `seenKey`). `offscreen`, `offscreenIn`, `jumpTo`, `setOffscreen` unchanged. The resting classes (`att-ring`,
  `att-edge`, `att-stale`, `att-dot`) stay until V277-48c.

(Split from V277-48 for the 20 KB cap.) §2.6: the halo becomes a steady cue; the kinds, priority, seen-store and
announcements do not change. The halo was also what took a row off the "N new ↓" count once it had scrolled into
view; that count stays, on its own rule: an unseen event's row counts as off screen until it has been in view once in
this page load.

- [ ] **Step 1: Write the failing tests**

`frontend/src/app/ui/attention/attention.directive.spec.ts`:

- Imports: `import { SbAttention } from './attention.directive';` (no `HALO_MS`); add
  `import { TradeRow } from '../../api/models';`, `import { MotionService } from '../motion/motion.service';` and
  `eventCue` to the `'./attention'` import. Delete the helper `const haloing = …`.
- Delete the tests `'halos persistent kinds only: …'`, `'never queues near or stale for a halo, even with an id'`,
  `'ignores an animationend bubbling from a nested host'`, `'ends a row halo when a cell animation bubbles up'`,
  `'pulses a halo, rests after HALO_MS or the animation end, and never replays it'`,
  `'caps at three; a removed host ends clean and frees its slot by priority'`,
  `'waits off screen and starts when the row scrolls in'` and
  `'registers an off-screen row for the count chip and drops it when it scrolls in'`. In their place, inside
  `describe('sbAttention (spec v253 §2.1-2.2)', …)`, add:

```ts
  it('never haloes: no kind, no id and no host carries att-halo, now or later (v277 §2.6)', () => {
    render((h) => { h.cues.set(ATTENTION_KINDS.map((kind) => cue(kind))); h.row.set(cue('stop', 'r')); h.kind.set('gap'); });
    const before = hosts().map((h) => h.className);
    vi.advanceTimersByTime(10_000);
    expect(hosts().map((h) => h.className)).toEqual(before);
    expect(el().querySelectorAll('.att-halo')).toHaveLength(0);
  });

  it('draws every cue at once, uncapped; a removed host ends clean', () => {
    render((h) => h.cues.set(['a', 'b', 'c', 'd', 'e'].map((id) => cue('new', id))));
    expect(hosts().map((h) => h.querySelector('.att-chip')?.textContent)).toEqual(Array(5).fill('New'));
    render((h) => h.cues.set([null, ...['b', 'c', 'd', 'e'].map((id) => cue('new', id))]));
    expect([hosts()[0].className, hosts()[0].querySelector('.att-chip')]).toEqual(['host', null]);
  });

  it('counts an unseen event as off screen until its row has been in view once', () => {
    vi.stubGlobal('IntersectionObserver', FakeIO);
    render((h) => h.cues.set([cue('stop', 'p1')]));
    const svc = TestBed.inject(AttentionService);
    FakeIO.last.emit(false);
    expect(svc.offscreen().get('stop:p1')).toBe(hosts()[0]);
    FakeIO.last.emit(true);
    expect([svc.offscreen().size, svc.hasNoticed(cue('stop', 'p1'))]).toEqual([0, true]);
    FakeIO.last.emit(false);
    expect(svc.offscreen().size).toBe(0);
    render((h) => h.cues.set([null]));
    render((h) => h.cues.set([cue('stop', 'p1')]));
    expect(svc.offscreen().size).toBe(0);
  });

  it('a removed host leaves the count, and near, stale and kind-only cues never join it', () => {
    vi.stubGlobal('IntersectionObserver', FakeIO);
    render((h) => h.cues.set([cue('new', 'a')]));
    FakeIO.last.emit(false);
    const svc = TestBed.inject(AttentionService);
    expect(svc.offscreen().size).toBe(1);
    render((h) => { h.cues.set([null, cue('near', 'n1'), cue('stale', 's1')]); h.kind.set('stop'); });
    expect(svc.offscreen().size).toBe(0);
    expect([svc.hasNoticed(cue('near', 'n1')), svc.hasNoticed(cue('stale', 's1'))]).toEqual([false, false]);
  });

  it('without an IntersectionObserver a cue counts as in view at once', () => {
    render((h) => h.cues.set([cue('filled', 'f1')]));
    const svc = TestBed.inject(AttentionService);
    expect([svc.offscreen().size, svc.hasNoticed(cue('filled', 'f1'))]).toEqual([0, true]);
  });
```

  and rename `'draws a kind-only cue with its chip and no halo, and clears it'` to
  `'draws a kind-only cue with its label, and clears it'`.
- After `describe('SbAttention chip cell (V253-14)', …)` add the release's cue test (spec, Testing and acceptance):

```ts
/* v277 Testing: stop, gap, target and fill reach the row and the announcer with motion removed.
 * src/test-setup.ts runs every spec with motion off. */
describe('cues reach the row and the announcer with motion off (v277 §2.6)', () => {
  const trade = (o: Partial<TradeRow>) => ({
    id: 'p1', origin: 'plan', status: 'ACTIVE', ticker: 'AAPL', direction: 'bullish', entry: 100, stop_loss: 96,
    risk_stop: 96, current_price: 105, current_price_stale: false, price_as_of: null, exit_price: null,
    leg_index: 0, leg_total: 1, close_reason: null, ...o,
  }) as TradeRow;

  it('draws stop, gap, target 1 and fill on their hosts, worded, and speaks each, stop and gap assertively', () => {
    expect(TestBed.inject(MotionService).animate()).toBe(false);
    const cues = [
      eventCue(trade({ status: 'CLOSED', close_reason: 'loss', exit_price: 96 })),
      eventCue(trade({ id: 'p2', status: 'CLOSED', close_reason: 'loss', exit_price: 94.4 })),
      eventCue(trade({ id: 'p3', status: 'PARTIAL' })),
      eventCue(trade({ id: 'p4' })),
    ];
    render((h) => h.cues.set(cues));
    expect(hosts().map((h) => [/\batt-(stop|gap|tp1|filled)\b/.exec(h.className)?.[1], h.querySelector('.att-chip')?.textContent]))
      .toEqual([['stop', 'Stop hit'], ['gap', 'Gapped past stop, −1.4R'], ['tp1', 'Target 1 hit'], ['filled', 'Filled']]);
    const svc = TestBed.inject(AttentionService);
    expect(svc.assertiveMessage().split('. ').sort()).toEqual(['AAPL gapped through stop, −1.4R', 'AAPL stop hit, −1.0R']);
    expect(svc.politeMessage().split('. ').sort()).toEqual(['AAPL TP1 hit', 'AAPL entry filled']);
    expect(el().querySelector('.att-halo')).toBeNull();
  });
});
```

`frontend/src/app/ui/attention/attention.service.spec.ts`, after `describe('AttentionService off-screen registry (spec §2.2)', …)`:

```ts
describe('AttentionService noticed rows (v277 §2.6)', () => {
  it('remembers, for this page load, that the row of a cue has been on screen; a gap and its stop share it', () => {
    const svc = service(memory([]));
    expect(svc.hasNoticed(cue('stop'))).toBe(false);
    svc.notice('stop:p1');
    expect([svc.hasNoticed(cue('stop')), svc.hasNoticed(cue('gap')), svc.hasNoticed(cue('new'))]).toEqual([true, true, false]);
    expect(svc.isSeen(cue('stop'))).toBe(false);
  });

  it('keeps no halo queue', () => {
    const source = readFileSync(join(process.cwd(), 'src/app/ui/attention/attention.service.ts'), 'utf8');
    expect(source).not.toMatch(/halo/i);
    expect(existsSync(join(process.cwd(), 'src/app/ui/attention/halo-queue.ts'))).toBe(false);
  });
});
```

with `import { existsSync, readFileSync } from 'node:fs';` and `import { join } from 'node:path';` at the top.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/attention/attention.directive.spec.ts --include src/app/ui/attention/attention.service.spec.ts`
Expected: FAIL — `hasNoticed` and `notice` do not exist; the directive still adds `att-halo` and caps at three.

- [ ] **Step 3: The service**

`frontend/src/app/ui/attention/attention.service.ts`:

- The `'./attention'` import becomes `import { AttentionCue, PERSISTENT_KINDS, seenKey } from './attention';`; delete
  `import { HaloQueue } from './halo-queue';`.
- Replace `halos`, `haloed`, `hasHaloed`, `requestHalo` and `releaseHalo` with:

```ts
  private readonly noticed = new Set<string>();

  /** v277 §2.6: this cue's row has been on screen once in this page load, so it no longer counts as off screen. */
  hasNoticed(cue: AttentionCue): boolean {
    return this.noticed.has(seenKey(cue));
  }

  notice(key: string): void {
    this.noticed.add(key);
  }
```

- The doc comment on `offscreen` becomes `/** Unseen event cues whose row has not been on screen yet this page load (spec §2.2, v277 §2.6). */`.

`git rm frontend/src/app/ui/attention/halo-queue.ts frontend/src/app/ui/attention/halo-queue.spec.ts`

- [ ] **Step 4: The directive**

`frontend/src/app/ui/attention/attention.directive.ts`:

- Delete `/** 3 x --dur-glow plus slack, … */` and `export const HALO_MS = 5000;`; the class doc comment becomes
  `/** Spec v253 §2.1, v277 §2.6: classes and label for every cue, all steady; no component writes cue CSS. */`.
- Delete the fields `timer` and `haloing`.
- In `show`, the last line becomes
  `if (PERSISTENT_KINDS.has(next.kind) && next.id && !this.attention.hasNoticed(next)) this.watch(next);`.
- `watch` becomes:

```ts
  /** v277 §2.6: an unseen event's row counts as off screen ("N new ↓") until it has been in view once.
   *  No IntersectionObserver counts as in view. */
  private watch(cue: AttentionCue): void {
    const key = seenKey(cue);
    if (typeof IntersectionObserver === 'undefined') return this.attention.notice(key);
    this.observer = new IntersectionObserver((entries) => {
      if (this.observer === null) return;
      const visible = entries[entries.length - 1].isIntersecting;
      this.attention.setOffscreen(key, visible ? null : this.host);
      if (!visible) return;
      this.attention.notice(key);
      this.observer.disconnect();
      this.observer = null;
    });
    this.observer.observe(this.host);
  }
```

- Delete `startHalo`, `onEnd`, `endHalo` and `stopHalo`.
- `clear` becomes:

```ts
  /** Final state on any change or removal (spec §4). */
  private clear(): void {
    const old = this.shown;
    if (old) {
      this.attention.setOffscreen(seenKey(old), null);
      this.host.classList.remove('att', `att-${old.kind}`, restOf(old.kind));
    }
    this.chip?.remove();
    this.observer?.disconnect();
    this.cells?.disconnect();
    this.cells = null;
    this.chip = null;
    this.observer = null;
    this.shown = null;
  }
```

Then `git grep -n "halo\|HALO" -- frontend/src/app/ui/attention/attention.directive.ts` prints nothing.

- [ ] **Step 5: The memory specs and the comments**

`frontend/src/app/workspaces/trades/trades.memory.spec.ts`: delete the two comment lines
`// The halo plays once per page load, …` / `// animation, not the page. The resting attention classes are still compared.`
and `vi.spyOn(AttentionService.prototype, 'requestHalo').mockImplementation(() => undefined);`, then the now unused
`import { AttentionService } from '../../ui/attention/attention.service';`.

`frontend/src/app/workspaces/trades/trade-detail.memory.spec.ts`: the same two comment lines and the spy go, then
`import { AttentionService } …` and `import { vi } from 'vitest';` if nothing else in the file uses them
(`git grep -n "vi\.\|AttentionService" -- <file>`).

Comments: `data-table.ts` `/** v253 §2: a row's attention cue (ring, chip, halo), or null. …` becomes
`/** v253 §2, v277 §2.6: a row's attention cue (its edge and label), or null. …`; in `positions-table.ts` and
`trades.ts` `seeded rows never draw, halo or speak` becomes `seeded rows never draw or speak`; in
`live-awaiting-section.ts` `so no halo and no announcement (the Book's rows carry those)` becomes
`so no announcement (the Book's rows carry it)`.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/attention/attention.directive.spec.ts --include src/app/ui/attention/attention.service.spec.ts --include src/app/ui/attention/attention-count.spec.ts --include src/app/ui/attention/row-cue.spec.ts --include src/app/workspaces/trades/trades.memory.spec.ts --include src/app/workspaces/trades/trade-detail.memory.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/dashboard/positions-table.spec.ts --include src/app/shell/live/live-awaiting-section.spec.ts --include src/app/ui/data-table/data-table.spec.ts`
Expected: PASS, 0 failed. `git grep -n "requestHalo\|releaseHalo\|hasHaloed\|HaloQueue\|HALO_MS\|att-halo" -- frontend/src/app ':!*.scss'`
prints only the gate strings above; `_motion.scss` still declares the halo CSS, read by nothing (V277-48d deletes it).
`git grep -nP "\x08" -- frontend/src frontend/scripts` prints nothing.

- [ ] **Step 7: Look at it**

At 1440 and 390 on Trades with two unseen fills below the fold: the panel header shows "2 new ↓"; tapping it scrolls
to the first; once both rows have been on screen the count is gone and the rows keep their label with nothing pulsing.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/app/ui/attention/attention.directive.ts frontend/src/app/ui/attention/attention.directive.spec.ts \
  frontend/src/app/ui/attention/attention.service.ts frontend/src/app/ui/attention/attention.service.spec.ts \
  frontend/src/app/workspaces/trades/trades.memory.spec.ts frontend/src/app/workspaces/trades/trade-detail.memory.spec.ts \
  frontend/src/app/ui/data-table/data-table.ts frontend/src/app/workspaces/dashboard/positions-table.ts \
  frontend/src/app/workspaces/trades/trades.ts frontend/src/app/shell/live/live-awaiting-section.ts
git commit -m "feat(ui): cues stay still; halo queue and timers gone, the off-screen count kept (v277 V277-48b)"
```

(`git rm` in Step 3 already staged the halo queue's two files.)

### Task V277-48c: Steady cue look: 3px edge, colours, warning glyph, no dimming; selected and cued apart

**Model:** sonnet — the directive drops its resting classes and draws the warning glyph through `createComponent`, the cue block of the motion home is rewritten, the warn gate gains a row, and the row specs pin "selected" and "cued" apart; the code is given.

**Files:**
- Modify: `frontend/src/app/ui/attention/attention.directive.ts`, `frontend/src/app/ui/attention/attention.directive.spec.ts`
- Modify: `frontend/src/styles/_motion.scss` (the cue rules), `frontend/src/app/ui/motion-css.spec.ts`
- Modify (created by release 1, V277-14): `frontend/src/app/ui/warn-readers.spec.ts` (`_motion.scss` leaves `EXEMPT` for `KEEP`)
- Modify: `frontend/src/app/ui/data-table/data-table.spec.ts`
- Modify (outside the ledger row, reported: they pin the resting classes or name the edge):
  `frontend/src/app/workspaces/trades/trades.spec.ts`, `frontend/src/app/shell/live/live-awaiting-section.spec.ts`,
  `frontend/src/app/workspaces/trades/trade-detail.spec.ts`

**Interfaces:**
- Consumes (V277-48b): `SbAttention` with no halo code; its spec's tests as V277-48b left them. (V277-47) `CUE_LABEL`.
  (Release 1, V277-14/15b) `warn-readers.spec.ts` with `KEEP: Record<path, [template, proof]>`, `EXEMPT` holding
  `'styles/_motion.scss'`; `icon.component.scss` `:host(.glyph)`; the glyph is `sb-icon` `name="risk"`, `title=""`.
  (V277-37) `tbody tr.row.selected > td { background: var(--accent-soft) }`, no shadow on `.pin`.
- Produces: a cue host carries exactly `att att-<kind>` (no `att-ring`, `att-edge`, `att-dot`; `att-stale` is now
  only the kind class); a `near` or `stale` label starts with `<sb-icon class="glyph">` (`risk`). `_motion.scss`:
  `.att-new, .att-filled, .att-tp1, .att-tp2, .att-expired` → `--accent`, `.att-stop, .att-gap` → `--neg`,
  `.att-near, .att-stale` → `--warn`; `tr.att > td:first-child` and `li.att` →
  `box-shadow: inset 3px 0 0 var(--att-color);`; no opacity, outline or dashed border on any cue rule. The halo rules
  and keyframes are still declared, read by nothing (V277-48d deletes them). `KEEP` gains
  `'styles/_motion.scss': ['app/ui/attention/attention.directive.ts', "setInput('name', 'risk')"]`.

(Split from V277-48 for the 20 KB cap.) §2.4 and §2.6, correction 8: a cue row is a 3px edge plus a label; the edge
is `--neg` for stop and gap, `--warn` for near and stale, `--accent` for the rest; `STALE` no longer dims; a row can
be selected and cued at once, told apart by element. The edge sits on the row's first cell, which is the pinned
ticker cell on every page from V277-36 on (Symbol first), so it stays in view while a wide table scrolls; the
release-1 warn gate (any `--warn` reader shows a glyph and words) is why near and stale labels gain the glyph.

- [ ] **Step 1: Write the failing tests**

`frontend/src/app/ui/attention/attention.directive.spec.ts`:

- `'gives each kind its class, its resting look and its chip'` becomes:

```ts
  it('gives each kind its class and its label, and no resting ring, edge or dot class (v277 §2.6)', () => {
    render((h) => h.cues.set(ATTENTION_KINDS.map((kind) => cue(kind))));
    hosts().forEach((h, i) => {
      const kind = ATTENTION_KINDS[i];
      expect(h.className, kind).toBe(`host att att-${kind}`);
      expect(h.querySelector(':scope > .att-chip')?.textContent, kind).toBe(CUE_LABEL[kind]);
    });
  });

  it('leads a near-stop or old-price label with the warning glyph, and no other (v277 §2.6, warn gate)', () => {
    render((h) => h.cues.set(ATTENTION_KINDS.map((kind) => cue(kind))));
    const glyphs = hosts().map((h) => h.querySelector(':scope > .att-chip > sb-icon.glyph svg') !== null);
    expect(glyphs).toEqual(ATTENTION_KINDS.map((kind) => kind === 'near' || kind === 'stale'));
    const near = hosts()[ATTENTION_KINDS.indexOf('near')].querySelector('.att-chip')!;
    expect([near.firstElementChild!.tagName, near.textContent]).toEqual(['SB-ICON', 'Near stop']);
    render((h) => h.cues.set([]));
    expect(el().querySelectorAll('sb-icon')).toHaveLength(0);
  });
```

- `'rings a table row and puts the chip in its first cell (Handoff 18)'` becomes
  `'puts a table row's label in its first cell (Handoff 18)'` with
  `expect([tr.className, tr.querySelector('td:first-child > .att-chip')?.textContent]).toEqual(['att att-stop', 'Stop hit']);`
  (keep its second line).
- In `'draws a kind-only cue with its label, and clears it'` the expected class name `'kind-only att att-gap att-ring'`
  becomes `'kind-only att att-gap'`.
- In `describe('attention resting styles', …)` delete `it('never boxes a trade row or card at rest: …', …)`
  (motion-css.spec.ts below pins the edge); `'pulses a table row as one outline: …'` stays until V277-48d.

`frontend/src/app/ui/motion-css.spec.ts`, in `describe('attention cues and the named exceptions (v253 §2.3)', …)`:

- `'colours the rings with the four existing tokens, never --glow-accent'` becomes:

```ts
  it('colours the cue --neg for stop and gap, --warn for near and stale, --accent for the rest (v277 §2.6)', () => {
    const colour = (cls: string) => bodiesFor(MOTION, cls).filter((body) => body.includes('--att-color:')).join(' ');
    expect(['.att-stop', '.att-gap'].map(colour)).toEqual(Array(2).fill('--att-color: var(--neg);'));
    expect(['.att-near', '.att-stale'].map(colour)).toEqual(Array(2).fill('--att-color: var(--warn);'));
    expect(['.att-new', '.att-filled', '.att-tp1', '.att-tp2', '.att-expired'].map(colour)).toEqual(Array(5).fill('--att-color: var(--accent);'));
    expect(attRules.some(({ body }) => body.includes('--glow-accent'))).toBe(false);
  });
```

- `'draws steady rings 2px and inset, and never glows on hover'` becomes:

```ts
  it("draws a 3px inset edge on a row's first cell and a card's side, and never glows on hover (v277 §2.6)", () => {
    expect(bodiesFor(MOTION, 'tr.att > td:first-child')).toEqual(['box-shadow: inset 3px 0 0 var(--att-color);']);
    expect(bodiesFor(MOTION, 'li.att')).toEqual(['box-shadow: inset 3px 0 0 var(--att-color);']);
    expect(MOTION).not.toMatch(/\.att-(?:ring|edge|dot)\b/);
    expect(attRules.filter(({ selector }) => selector.includes(':hover'))).toEqual([]);
  });

  it('never dims or dashes a cue, an old price included (v277 correction 8)', () => {
    for (const { selector, body } of attRules) expect(body, selector).not.toMatch(/opacity|outline|dashed/);
  });
```

`frontend/src/app/ui/warn-readers.spec.ts`: delete the `'styles/_motion.scss': …` entry from `EXEMPT` and add to `KEEP`,
last (name order):

```ts
  'styles/_motion.scss': ['app/ui/attention/attention.directive.ts', "setInput('name', 'risk')"],
```

`frontend/src/app/ui/data-table/data-table.spec.ts`, `AttentionHost`: the template gains `[selection]="selection()"`
after `[cardsAt]="cards()"`, and the class gains `readonly selection = signal<SelectionModel | null>(null);`. In
`describe('DataTable rowAttention (spec v253 §2, Handoff 18)', …)`: `'rings a cued row and puts its chip in the
identity (pinned) cell, not the first'` becomes `'cues a row and puts its label in the identity (pinned) cell, not the
first'`, its class assertion `expect.arrayContaining(['att', 'att-stop', 'att-ring'])` becomes
`expect.arrayContaining(['att', 'att-stop'])`; `'no rowAttention: no ring, no chip, …'` becomes
`'no rowAttention: no cue, no label, …'`; and add:

```ts
  it('tells a selected row from a cued one by element: a tint on its cells, an edge on its first cell, words in its pin cell (v277 §2.4, correction 8)', async () => {
    const fixture = mount();
    const selection = new SelectionModel(signal(['a', 'b']));
    fixture.componentInstance.selection.set(selection);
    selection.select('a');
    fixture.detectChanges();
    await fixture.whenStable();
    const [a, b] = Array.from((fixture.nativeElement as HTMLElement).querySelectorAll<HTMLElement>('tbody tr.row'));
    expect([a.classList.contains('selected'), a.classList.contains('att-stop'), a.querySelector('td.pin .att-chip')?.textContent])
      .toEqual([true, true, 'Stop hit']);
    selection.select('b');
    fixture.detectChanges();
    expect([a.classList.contains('selected'), a.classList.contains('att'), b.classList.contains('selected'), b.classList.contains('att')])
      .toEqual([false, true, true, false]);
    const edge = ruleBody(compileScssFile('styles/_motion.scss'), 'tr.att > td:first-child');
    expect(edge).toContain('box-shadow: inset 3px 0 0 var(--att-color)');
    expect(edge).not.toMatch(/background/);
    expect(tableRule('tbody tr.row.selected > td')).not.toMatch(/box-shadow/);
  });
```

with `import { compileScssFile } from '../testing/compile-scss';` added to the imports (`ruleBody`, `tableRule` and
`SelectionModel` are there already).

`frontend/src/app/workspaces/trades/trades.spec.ts`: `'rings an unseen fill with its chip; a row click marks it seen and
the ring drops'` becomes `'cues an unseen fill with its label; a row click marks it seen and the cue drops'`, and its
`expect.arrayContaining(['att', 'att-filled', 'att-ring'])` becomes `expect.arrayContaining(['att', 'att-filled'])`.

`frontend/src/app/shell/live/live-awaiting-section.spec.ts`: `expect.arrayContaining(['att', 'att-new', 'att-dot'])`
becomes `expect.arrayContaining(['att', 'att-new'])`.

`frontend/src/app/workspaces/trades/trade-detail.spec.ts`: `'keeps the near-stop edge on the title while the condition
holds (V253-15)'` becomes `'keeps the near-stop label, with its warning glyph, on the title while the condition holds
(V253-15)'`, and after its `.toBe('Near stop')` line add
`expect(titleOf(el).querySelector('.att-chip > sb-icon.glyph')).not.toBeNull();`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/attention/attention.directive.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/warn-readers.spec.ts --include src/app/ui/data-table/data-table.spec.ts`
Expected: FAIL — hosts still carry `att-ring`/`att-edge`/`att-dot`, no glyph is drawn, `_motion.scss` still colours
tp1/tp2 `--pos` and expired `--warn`, rings 2px, dims stale, has no 3px edge; the warn gate finds no proof.

- [ ] **Step 3: The directive**

`frontend/src/app/ui/attention/attention.directive.ts`:

- The `@angular/core` import adds `ComponentRef`, `EnvironmentInjector` and `createComponent`; add
  `import { Icon } from '../icon';`.
- Replace `const REST: …` and `const restOf = …` with:

```ts
/** v277 §2.6: near stop and an old price read --warn, so their label leads with the warning glyph (release 1's rule). */
const WARNED: ReadonlySet<AttentionKind> = new Set<AttentionKind>(['near', 'stale']);
```

- Add the fields `private readonly env = inject(EnvironmentInjector);` and
  `private glyph: ComponentRef<Icon> | null = null;`.
- In `show`, `this.host.classList.add('att', \`att-${next.kind}\`, restOf(next.kind));` becomes
  `this.host.classList.add('att', \`att-${next.kind}\`);`, and `this.chip.textContent = next.chip;` becomes:

```ts
    if (WARNED.has(next.kind)) this.chip.append(this.warningGlyph());
    this.chip.append(next.chip);
```

- Add, after `awaitCells`:

```ts
  /** The release-1 glyph, `<sb-icon class="glyph" name="risk" title="" />`, made by hand: the label is built outside a template. */
  private warningGlyph(): HTMLElement {
    const host = this.host.ownerDocument.createElement('sb-icon');
    const ref = createComponent(Icon, { environmentInjector: this.env, hostElement: host });
    ref.setInput('name', 'risk');
    ref.setInput('title', '');
    ref.changeDetectorRef.detectChanges();
    host.classList.add('glyph');
    this.glyph = ref;
    return host;
  }
```

- In `clear`, the class removal becomes `this.host.classList.remove('att', \`att-${old.kind}\`);`, and before
  `this.chip?.remove();` add `this.glyph?.destroy();`, after it `this.glyph = null;`.

- [ ] **Step 4: The cue rules**

`frontend/src/styles/_motion.scss`: replace from the comment `/* ===== Attention cues (spec v253 §2), drawn by
[sbAttention] only =====` down to and including `tr.stale > td { … }` — that is the comment, release 1's
`/* v277 §1.2: release 2 re-classifies these cues … */` line, the four colour rules, `.att-ring:not(tr, .compact-row)`,
`.att-edge:not(tr), tr.att-edge > td:first-child`, `.att-stale { opacity: .55; }`, `.att-stale:not(tr) { … }` and
`tr.att-stale > td { … }` — with:

```scss
/* ===== Attention cues (spec v253 §2.1, v277 §2.6), drawn by [sbAttention] only =====
 * Steady: a cued row draws a 3px edge on its first cell (a list card on its left
 * side) and its worded label (.att-chip) in the ticker cell, its own line on a
 * phone card. The edge is an inset box-shadow: it adds no width and stays on the
 * pinned cell's opaque background. A selected row is a background tint
 * (data-table.component.scss), so the two share no property and can coexist.
 * Stop and gap are --neg; near stop and an old price --warn, their label led by
 * the warning glyph the directive draws; the rest --accent. Nothing dims, rings
 * or dashes. */
.att-new, .att-filled, .att-tp1, .att-tp2, .att-expired { --att-color: var(--accent); }
.att-stop, .att-gap { --att-color: var(--neg); }
.att-near, .att-stale { --att-color: var(--warn); }
tr.att > td:first-child { box-shadow: inset 3px 0 0 var(--att-color); }
li.att { box-shadow: inset 3px 0 0 var(--att-color); }
```

The `.att-halo:not(tr)`, `tr.att-halo > td` and the two `--att-left` / `--att-right` rules that follow stay (V277-48d).
`.att-chip { … }` and `li.att > .att-chip { … }` stay as they are; delete
`.att-dot:not(.att-halo) .att-chip::before { … }`.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/attention/attention.directive.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/motion-home.spec.ts --include src/app/ui/warn-readers.spec.ts --include src/app/ui/data-table/data-table.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/trades/trade-detail.spec.ts --include src/app/shell/live/live-awaiting-section.spec.ts --include src/app/workspaces/dashboard/positions-table.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/type-gates.spec.ts`
Expected: PASS, 0 failed. `git grep -n "att-ring\|att-edge\|att-dot" -- frontend/src` prints only the gate patterns
above. `git grep -nP "\x08" -- frontend/src frontend/scripts` prints nothing.

- [ ] **Step 6: Look at it**

At 1440, 768 and 390, in both themes, on Trades and Dashboard: an unseen fill shows a 3px accent edge on the ticker
cell and "Filled"; a stopped trade a red edge and "Stop hit"; a near-stop row an amber edge and the warning glyph
before "Near stop"; an old price no longer greys the row. Select a cued row (Trades split view from 1024): the accent
tint fills the row and the edge and label stay readable on it. Scroll a wide table sideways: the edge stays on the
pinned ticker cell. On a phone card the edge runs down the card's left side and the label sits on its own line.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/ui/attention/attention.directive.ts frontend/src/app/ui/attention/attention.directive.spec.ts \
  frontend/src/styles/_motion.scss frontend/src/app/ui/motion-css.spec.ts frontend/src/app/ui/warn-readers.spec.ts \
  frontend/src/app/ui/data-table/data-table.spec.ts frontend/src/app/workspaces/trades/trades.spec.ts \
  frontend/src/app/shell/live/live-awaiting-section.spec.ts frontend/src/app/workspaces/trades/trade-detail.spec.ts
git commit -m "feat(ui): a cue is a steady 3px edge and a worded label; near and old price carry the warning glyph (v277 V277-48c)"
```

### Task V277-48d: The halo's CSS, keyframes and `--dur-glow` deleted; the token fixture regenerated

**Model:** haiku — named deletions in two stylesheets, their pinning tests rewritten as absence checks, one fixture regenerated by its script; nothing to design.

**Files:**
- Modify: `frontend/src/styles/_motion.scss`, `frontend/src/app/ui/motion-css.spec.ts`
- Modify: `frontend/src/app/ui/attention/attention.directive.spec.ts` (the last halo style test)
- Modify: `frontend/src/styles/_tokens.scss`, `frontend/src/app/ui/tokens.spec.ts`
- Regenerate: `tests/charts/resolved_tokens.json` (by `python scripts/dev/dump_tokens.py`, never by hand)
- Modify (outside the ledger row, reported: they name the halo as the one licensed shadow):
  `frontend/src/app/ui/primitives.spec.ts`, `frontend/src/app/ui/testing/scss-rules.ts`,
  `frontend/src/app/ui/scss-rules.spec.ts`

**Interfaces:**
- Consumes (V277-48b): nothing adds `att-halo`. (V277-48c) the cue block ending in the halo rules; the motion-css
  attention tests as 48c left them. (V277-46b) the row-motion block, its keyframes and its reduced-motion lines are
  gone, so no `li.row-enter.att-halo` / `li.row-leave.att-halo` rule is left to delete here.
- Produces: no `att-halo`, `sb-att-halo`, `sb-att-halo-cell`, `--att-left`, `--att-right` or `--dur-glow` anywhere in
  `frontend/src`; `tests/charts/resolved_tokens.json` without `"dur-glow"`. `_motion.scss` no longer a `rawShadows`
  home: its one shadow, the cue edge, is inset and passes the rule anyway.

(Split from V277-48 for the 20 KB cap.) §2.6 deletes the halo; the Global Constraints have the fixture regenerated
whenever a token goes.

- [ ] **Step 1: Write the failing tests**

`frontend/src/app/ui/motion-css.spec.ts`:

- Delete `'sb-att-halo', 'sb-att-halo-cell',` and its comment line `// v253 §2: the attention halo, the named box-shadow exception`
  from `KEYFRAMES`; delete `const GLOW_KEYFRAMES = …`. `COLLAPSE_KEYFRAMES` is already gone (V277-46b), so
  `NEW_KEYFRAMES` loses its filter: `const NEW_KEYFRAMES = KEYFRAMES.slice(KEYFRAMES.indexOf('sb-fade-in'));`.
- The describe comment becomes `/* Spec v253 §2.3, v277 §2.6: nothing animates box-shadow or grid-template-rows. */`
  and V277-46b's test `'animates box-shadow only in the halo keyframes and grid-template-rows in none (v277 §2.6)'` becomes:

```ts
  it('animates box-shadow nowhere and grid-template-rows nowhere (v277 §2.6)', () => {
    expect(animating('box-shadow')).toEqual([]);
    expect(animating('grid-template-rows')).toEqual([]);
  });
```

- `'runs the halo three times over --dur-glow, a static 2px ring under reduced motion'` becomes:

```ts
  it('keeps no halo: no rule, keyframe, reduced-motion line or duration (v277 §2.6)', () => {
    expect(MOTION).not.toMatch(/att-halo|--att-(?:left|right)|--dur-glow/);
    expect(reducedMotionBlock(MOTION)).not.toContain('.att');
  });
```

- `'keeps fades and colour: flash, backdrop, strip fade-in, halo blink, …'` stays as it is (the bot-status
  `sb-halo-blink` is the profile menu's status dot, not a cue).

`frontend/src/app/ui/attention/attention.directive.spec.ts`: delete
`it('pulses a table row as one outline: only its end cells draw a side edge', …)`, then the now empty
`describe('attention resting styles', …)`, then `readFileSync`/`join` imports if nothing else in the file uses them.

`frontend/src/app/ui/tokens.spec.ts`: delete `'--dur-glow',` from `REQUIRED` and reword its comment's last line to
`// --dur-enter (v195 had deleted it), with --stagger; v277 §2.6 deleted --dur-glow with the halo`; delete
`'--dur-glow': '1600ms',` from `DURATIONS` and `expect(resolveToken('--dur-glow')).toBe('1600ms');`; add after
`'reaches jsdom as plain values, and the scale not at all'`:

```ts
  it('has no --dur-glow: the halo it timed is gone (v277 §2.6)', () => {
    expect(() => resolveToken('--dur-glow')).toThrow(/not a token/);
    expect(readFileSync(join(process.cwd(), 'src/styles/_tokens.scss'), 'utf8')).not.toContain('--dur-glow');
  });
```

(add the `node:fs` / `node:path` imports if the file lacks them).

`frontend/src/app/ui/primitives.spec.ts`: in the G3 doc comment `v195 §1.2 deleted both, so _motion.scss casts none.`
stays; `'_motion.scss casts a shadow only in the attention halo keyframes (v195 §1.2, v253 §2)'` becomes:

```ts
  it('_motion.scss casts no shadow: its cue edge is inset (v195 §1.2, v277 §2.6)', () => {
    const motion = readFileSync(join(process.cwd(), 'src/styles/_motion.scss'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
    expect(shadows(motion)).toEqual([]);
    expect(motion).toContain('box-shadow: inset 3px 0 0 var(--att-color)');
  });
```

`frontend/src/app/ui/scss-rules.spec.ts`: in `'flags a hand-written transition, passes the mixin, a .transition
selector and a home'` replace the `sb-att-halo` line with

```ts
    expect(rawShadows('styles/_motion.scss', 'tr.att > td:first-child { box-shadow: inset 3px 0 0 var(--att-color); }')).toEqual([]);
    expect(rawShadows('styles/_motion.scss', '@keyframes x { from { box-shadow: 0 0 0 4px var(--accent); } }')).toEqual(['styles/_motion.scss:1']);
```

(the second line fails until `_motion.scss` leaves the `rawShadows` homes: a cast shadow there is flagged again).

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/motion-css.spec.ts --include src/app/ui/tokens.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/scss-rules.spec.ts`
Expected: FAIL — `_motion.scss` still declares `sb-att-halo` and the halo rules; `--dur-glow` still resolves; `_motion.scss`
is still a `rawShadows` home.

- [ ] **Step 3: Implement**

`frontend/src/styles/_motion.scss`:

- Delete the four halo rules after the cue block: `.att-halo:not(tr) { animation: sb-att-halo … }`,
  `tr.att-halo > td { animation: sb-att-halo-cell … }`, `tr.att-halo > td:first-child { --att-left: 2px; }`,
  `tr.att-halo > td:last-child { --att-right: -2px; }` (and any comment line above them that names the halo).
- Delete `@keyframes sb-att-halo { … }` and `@keyframes sb-att-halo-cell { … }`.
- In the reduced-motion block delete `:root .att-halo:not(tr) { … }` and `:root tr.att-halo > td { … }`.
- In the reduced-motion header list delete ` *   attention halo           a static 2px ring` (and
  ` *   new card with a halo …` if V277-46b left it).
- Any other comment that still says "halo" of a cue (`git grep -n "halo" -- frontend/src/styles/_motion.scss`) is
  reworded to drop it; `sb-halo-blink` and its `/* bot-status halo */` comment stay (the status dot).

`frontend/src/styles/_tokens.scss`: delete `--dur-glow: 1600ms;` and the comment line
`*   --dur-glow     v253: one attention halo pulse`.

`frontend/src/app/ui/testing/scss-rules.ts`: `rawShadows: ['styles/_mixins.scss', 'styles/_tokens.scss'],` and delete
the comment line `// _motion.scss: the attention halo keyframes (v253 §1).`.

Regenerate the token fixture, then check it:

```bash
python scripts/dev/dump_tokens.py
python scripts/dev/dump_tokens.py --check
git diff --stat tests/charts/resolved_tokens.json
```

Expected: `--check` exits 0; the diff is one line, `"dur-glow": "1600ms",` removed.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/motion-css.spec.ts --include src/app/ui/motion-home.spec.ts --include src/app/ui/tokens.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/attention/attention.directive.spec.ts --include src/app/ui/warn-readers.spec.ts`
Expected: PASS, 0 failed. Then `python scripts/dev/testrun.py file tests/dev/test_dump_tokens.py` passes, and
`git grep -n "att-halo\|sb-att-halo\|dur-glow\|--att-left\|--att-right" -- frontend/src tests/charts` prints only the
absence checks of Step 1. `git grep -nP "\x08" -- frontend/src frontend/scripts` prints nothing.

- [ ] **Step 5: Look at it**

At 1440 and 390 with the OS set to reduced motion and then not: a new fill, a stop and a near-stop row look the same
in both, a still edge and a label, and nothing on Trades, Dashboard or the trade detail pulses.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/styles/_motion.scss frontend/src/app/ui/motion-css.spec.ts \
  frontend/src/app/ui/attention/attention.directive.spec.ts frontend/src/styles/_tokens.scss \
  frontend/src/app/ui/tokens.spec.ts tests/charts/resolved_tokens.json frontend/src/app/ui/primitives.spec.ts \
  frontend/src/app/ui/testing/scss-rules.ts frontend/src/app/ui/scss-rules.spec.ts
git commit -m "feat(ui): the attention halo's CSS, keyframes and --dur-glow deleted; token fixture regenerated (v277 V277-48d)"
```

