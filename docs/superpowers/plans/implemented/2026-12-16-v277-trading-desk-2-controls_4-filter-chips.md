# v277 — Trading desk, release 2, part 4: filter chips, the row-end summary, toolbar callers

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§2.3 and "Brief-time corrections, release 2", correction 1, which wins over §2.3)
**Index:** [2026-12-16-v277-trading-desk-2-controls_0-index.md](2026-12-16-v277-trading-desk-2-controls_0-index.md): Goal, Global Constraints, Parallelisation, the ledger and `## Handoff` live there and bind every task below.

Tasks V277-29, V277-29b, V277-30, V277-31 (29b split at writing time, task cap). They build on part 3's V277-28 and
V277-28b: the toolbar's `splitControls`, `hidden`, `hiddenActive`, `wide`, `open`, the always-rendered
`button.toolbar-sheet-button` (`#moreButton`), `.toolbar-popover` / `.toolbar-popover-body`, `.toolbar-sheet[id]` and
`onDismissed`. Trades code also uses V277-26's `rangeSummary` (`ui/date-presets.ts`), V277-25's
`render(footer?, providers: Provider[] = [])` and its `ViewportService` / `viewportStub` imports in `trades.spec.ts`.
Line numbers are of `main` before release 2; earlier release-2 tasks move them, so each edit also names the text it
replaces.

Correction 1 as amended (`c23db64b2`): the removable chip line sits under the toolbar and exists only while a hidden
filter is active, listing only hidden active filters; the "N active · Clear all" summary ends the toolbar row and shows
whenever any filter is active, inline or hidden, so Clear all never disappears. `FilterBar` is deleted once its summary
lives on the toolbar (index Handoff item 3); `FilterChips` stays.

# Phase 8: The chip line and the row-end summary

### Task V277-29: Toolbar chip line and row-end summary

**Model:** sonnet — two new template blocks and three public members on a component that reparents its content, pinned by DOM and compiled-CSS tests.

Split at writing time (task cap): this task builds the chip line and the summary on `sb-toolbar`; **V277-29b**
retires `FilterBar` and moves its last callers (Trades, the gallery, `controls.spec.ts`) onto the toolbar summary. The
ledger row's files and contracts are the union.

**Files:**
- Modify: `frontend/src/app/ui/toolbar.ts`, `frontend/src/app/ui/toolbar.component.scss`, `frontend/src/app/ui/toolbar.spec.ts`
- Read only: `frontend/src/app/ui/button.ts` (`button[sb-button]`, `variant`), `frontend/src/app/ui/icon.ts` (`sb-icon`, `name="close"` exists at :61, always `aria-hidden`)

**Interfaces:**
- Consumes (V277-28/28b): `Toolbar.hidden: Signal<ToolbarControl[]>`, `Toolbar.hiddenActive`, `wide`, the template
  with `#moreButton`, `.toolbar-popover` (`#popoverHost` body), `.toolbar-sheet` (`#sheetHost`), `.toolbar-source`, the
  `moreButton` view child and `onDismissed`.
- Produces (V277-29b, V277-30, V277-31 use these):
  - `ToolbarControl.chip?: string | null` — the chip's words while the control is hidden and active; the `label` when
    absent or empty.
  - `Toolbar.activeTotal = input(0)` — every active filter, inline or hidden, as the caller counts them.
  - `Toolbar.removed = output<string>()` — a chip's control id; `Toolbar.clearedAll = output<void>()`.
  - Markup: `span.toolbar-summary` (a direct child of `sb-toolbar`, right after More filters) holding
    `span.toolbar-active.num` "<N> active" and `button.toolbar-clear[sb-button][variant=ghost]` "Clear all", rendered
    only while `activeTotal() > 0`; `div.toolbar-chips[role=group][aria-label="Hidden filters in use"]`, rendered only
    while a hidden control is active, holding one `button.filter-chip` per hidden active control
    (`aria-label` "Remove <words>", `span.filter-chip-text` + `sb-icon[name=close]`). A removed chip hands focus to
    More filters.

- [ ] **Step 1: Write the failing tests**

Append to `frontend/src/app/ui/toolbar.spec.ts`:

```ts
@Component({
  imports: [Toolbar],
  template: `
    <sb-toolbar
      [controls]="controls()"
      [viewportAt]="viewportAt()"
      [activeTotal]="activeTotal()"
      (removed)="onRemoved($event)"
      (clearedAll)="onCleared()"
    >
      <button slot="status">Status</button>
      <button slot="ticker">Ticker</button>
      <button slot="badge">Badge</button>
    </sb-toolbar>
  `,
})
class ChipHost {
  readonly viewportAt = signal<Viewport | null>('sm');
  readonly activeTotal = signal(0);
  readonly controls = signal<ToolbarControl[]>([
    { id: 'status', label: 'Status' },
    { id: 'ticker', label: 'Ticker', inlineFrom: 'md' },
    { id: 'badge', label: 'Badge', inlineFrom: 'md' },
  ]);
  readonly removed: string[] = [];
  cleared = 0;
  onRemoved(id: string): void {
    this.removed.push(id);
  }
  onCleared(): void {
    this.cleared += 1;
  }
}

describe('sb-toolbar chip line and row-end summary (v277 §2.3, correction 1)', () => {
  let fixture: ComponentFixture<ChipHost>;
  let host: ChipHost;
  const el = () => fixture.nativeElement as HTMLElement;
  const chips = () => [...el().querySelectorAll<HTMLButtonElement>('.toolbar-chips .filter-chip')];
  const summary = () => el().querySelector('sb-toolbar > .toolbar-summary');
  const set = (controls: ToolbarControl[], activeTotal: number, viewport: Viewport = 'sm') => {
    host.controls.set(controls);
    host.activeTotal.set(activeTotal);
    host.viewportAt.set(viewport);
    fixture.detectChanges();
  };

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(ChipHost);
    host = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('draws no chip line and no summary while no filter is on', () => {
    expect(el().querySelector('.toolbar-chips')).toBeNull();
    expect(summary()).toBeNull();
  });

  it('lists each hidden active filter as a removable chip in its own words, and only those', () => {
    set([
      { id: 'status', label: 'Status', active: true, chip: 'Status: Open' },
      { id: 'ticker', label: 'Ticker', inlineFrom: 'md', active: true, chip: 'Ticker: AAPL' },
      { id: 'badge', label: 'Badge', inlineFrom: 'md', active: true },
    ], 3);
    const line = el().querySelector('.toolbar-chips')!;
    expect([line.getAttribute('role'), line.getAttribute('aria-label')]).toEqual(['group', 'Hidden filters in use']);
    expect(chips().map((chip) => chip.querySelector('.filter-chip-text')!.textContent!.trim()))
      .toEqual(['Ticker: AAPL', 'Badge']);
    expect(chips().map((chip) => chip.getAttribute('aria-label'))).toEqual(['Remove Ticker: AAPL', 'Remove Badge']);
    expect(chips().every((chip) => chip.type === 'button' && chip.querySelector('sb-icon') !== null)).toBe(true);
  });

  it('keeps the chip line in popover mode too: it is about what is hidden, not where', () => {
    set([
      { id: 'status', label: 'Status' },
      { id: 'ticker', label: 'Ticker', inlineFrom: 'lg', active: true, chip: 'Ticker: AAPL' },
      { id: 'badge', label: 'Badge', inlineFrom: 'lg' },
    ], 1, 'md');
    expect(chips().map((chip) => chip.textContent!.trim())).toEqual(['Ticker: AAPL']);
  });

  it('emits the control id when a chip is removed, and hands focus to More filters', () => {
    set([
      { id: 'status', label: 'Status' },
      { id: 'ticker', label: 'Ticker', inlineFrom: 'md', active: true, chip: 'Ticker: AAPL' },
      { id: 'badge', label: 'Badge', inlineFrom: 'md' },
    ], 1);
    chips()[0].click();
    expect(host.removed).toEqual(['ticker']);
    expect(document.activeElement).toBe(el().querySelector('.toolbar-sheet-button'));
  });

  it('drops the chip line when only an inline filter is on, and keeps the summary', () => {
    set([
      { id: 'status', label: 'Status', active: true, chip: 'Status: Open' },
      { id: 'ticker', label: 'Ticker', inlineFrom: 'md' },
      { id: 'badge', label: 'Badge', inlineFrom: 'md' },
    ], 1);
    expect(el().querySelector('.toolbar-chips')).toBeNull();
    expect(summary()).not.toBeNull();
  });

  it('ends the row with "N active" and Clear all even when every control is inline', () => {
    set([
      { id: 'status', label: 'Status', active: true },
      { id: 'ticker', label: 'Ticker', inlineFrom: 'md', active: true },
      { id: 'badge', label: 'Badge', inlineFrom: 'md' },
    ], 2, 'xl');
    expect((el().querySelector('.toolbar-sheet-button') as HTMLButtonElement).hidden).toBe(true);
    expect(el().querySelector('.toolbar-chips')).toBeNull();
    expect(summary()!.querySelector('.toolbar-active')!.textContent!.trim()).toBe('2 active');
    const clear = summary()!.querySelector<HTMLButtonElement>('button.toolbar-clear')!;
    expect(clear.textContent!.trim()).toBe('Clear all');
    expect(clear.classList).toContain('ghost');
    // In the row, after More filters: the summary is the toolbar's own child.
    expect(el().querySelector('.toolbar-sheet-button')!.nextElementSibling).toBe(summary());
  });

  it('clears every filter in one click', () => {
    set([{ id: 'status', label: 'Status', active: true }], 1);
    summary()!.querySelector<HTMLButtonElement>('.toolbar-clear')!.click();
    expect(host.cleared).toBe(1);
  });

  it('pushes the summary to the row end and gives the chips their own wrapping line', () => {
    expect(toolbarRule('.toolbar-summary')).toContain('margin-left: auto');
    const line = toolbarRule('.toolbar-chips');
    expect(line).toContain('flex: 1 1 100%');
    expect(line).toContain('flex-wrap: wrap');
    const chip = toolbarRule('.filter-chip');
    expect(chip).toContain('min-height: var(--control-h)');
    expect(chip).toContain('border: 1px solid var(--border-strong)');
    expect(chip).toContain('border-radius: var(--chip-radius)');
    expect(chip).not.toContain('accent');
    expect(toolbarRule('.filter-chip:focus-visible')).toContain('outline: 1px solid var(--accent)');
    expect(toolbarRule('.filter-chip-text')).toContain('text-overflow: ellipsis');
  });
});
```

The flat-family gate already in this file (`FAMILY` includes `toolbar.ts`) covers the new rules: no shadow, no
transform, chip or inner radius only, the accent only on `:focus-visible`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/toolbar.spec.ts`
Expected: FAIL — `activeTotal` is not a known input of `sb-toolbar` (and `removed` / `clearedAll` are not outputs).

- [ ] **Step 3: Extend `ToolbarControl` and the `Toolbar` class**

In `frontend/src/app/ui/toolbar.ts`:

1. Add `output,` to the `@angular/core` import (alphabetical, after `input,`), and below the `./priority` import add:

```ts
import { Button } from './button';
import { Icon } from './icon';
```

2. In the file's doc comment, after the More filters lines V277-28/28b added, add:

```text
 * An active filter behind it shows as a removable chip on a line under the
 * row; "N active" and Clear all end the row whenever any filter is on,
 * inline or hidden, so Clear all never disappears (v277 §2.3, correction 1).
```

3. In `ToolbarControl`, replace the `active` member's comment and add `chip`:

```ts
  /** Non-default: counted by More filters (n) and, while hidden, shown as a
   *  removable chip. See v95 §5 guard 1 and v277 §2.3. */
  active?: boolean;
  /** The chip's words while this control is hidden and active ("Ticker:
   *  AAPL"); the label when absent or empty. */
  chip?: string | null;
```

4. In `@Component`, `imports: [PopoverPanel],` becomes `imports: [PopoverPanel, Button, Icon],`.

5. In the class, below `readonly viewportAt = input<Viewport | null>(null);` add:

```ts
  /** v277 §2.3: every active filter, inline or hidden, as the caller counts
   *  them; above 0 the row ends with "N active" and Clear all. */
  readonly activeTotal = input(0);
  /** A chip's remove: the id of the control whose filter to reset. */
  readonly removed = output<string>();
  /** Clear all: reset every filter, inline or hidden. */
  readonly clearedAll = output<void>();
```

   and below `readonly hiddenActive = …;` add:

```ts
  /** The chip line: each hidden control that is narrowing the data, in its own words. */
  protected readonly chips = computed(() =>
    this.hidden()
      .filter((control) => control.active)
      .map((control) => ({ id: control.id, text: control.chip || control.label })),
  );
```

   and above `protected onDismissed(` add:

```ts
  /** The chip leaves with its filter; More filters stays, since its control is still hidden. */
  protected remove(id: string): void {
    this.removed.emit(id);
    this.moreButton().nativeElement.focus();
  }
```

- [ ] **Step 4: Add the summary and the chip line to the template**

In the same file, between the More filters `<button … >{{ buttonText() }}</button>` and the
`<!-- Never inside an @if … -->` comment above `.toolbar-popover`, insert:

```html
    <!-- v277 §2.3: the summary ends the row whenever any filter is on, inline or hidden. -->
    @if (activeTotal() > 0) {
      <span class="toolbar-summary">
        <span class="toolbar-active num">{{ activeTotal() }} active</span>
        <button sb-button variant="ghost" type="button" class="toolbar-clear" (click)="clearedAll.emit()">Clear all</button>
      </span>
    }
```

and between the closing `</div>` of `.toolbar-popover` and the `<div class="toolbar-sheet" …>` line insert:

```html
    <!-- v277 §2.3: one removable chip per hidden active filter; the line exists only while there is one. -->
    @if (chips().length) {
      <div class="toolbar-chips" role="group" aria-label="Hidden filters in use">
        @for (chip of chips(); track chip.id) {
          <button type="button" class="filter-chip" [attr.aria-label]="'Remove ' + chip.text" (click)="remove(chip.id)">
            <span class="filter-chip-text">{{ chip.text }}</span>
            <sb-icon name="close" title="" />
          </button>
        }
      </div>
    }
```

Neither block holds a reparenting host (`#inlineHost`, `#popoverHost`, `#sheetHost`, `#sourceHost` stay outside every
`@if`), so a slotted control is never inside a destroyed view.

- [ ] **Step 5: Style the summary and the chips**

In `frontend/src/app/ui/toolbar.component.scss`:

- In the comment above `.toolbar-sheet` ("Selects in the sheet share one width rule …"), replace
  `(the rule sb-filter-bar's container query already uses)` with `(the old filter bar's rule, v179)`.
- After the `.toolbar-popover-body` rule (V277-28b) add:

```scss
/* v277 §2.3: "N active" and Clear all end the toolbar row whenever a filter
   is on, inline or hidden; margin-left: auto keeps them at the end of the
   line they land on. */
.toolbar-summary {
  display: inline-flex;
  align-items: center;
  gap: var(--space-8);
  margin-left: auto;
}
.toolbar-active {
  color: var(--text-secondary);
  font-size: var(--text-table);
}
/* v277 §2.3: the hidden active filters, one removable chip each, on their
   own wrapping line under the row. */
.toolbar-chips {
  display: flex;
  flex: 1 1 100%;
  flex-wrap: wrap;
  gap: var(--space-6);
  min-width: 0;
}
.filter-chip {
  display: inline-flex;
  align-items: center;
  gap: var(--space-6);
  min-height: var(--control-h);
  max-width: 100%;
  padding: 0 var(--space-8);
  background: transparent;
  border: 1px solid var(--border-strong);
  border-radius: var(--chip-radius);
  color: var(--text);
  font: inherit;
  font-size: var(--text-table);
  cursor: pointer;
  @include transition(background-color);
}
.filter-chip-text {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.filter-chip sb-icon {
  flex: 0 0 auto;
  color: var(--text-secondary);
}
.filter-chip:hover {
  background: var(--surface-raised);
}
.filter-chip:focus-visible {
  outline: 1px solid var(--accent);
  outline-offset: 2px;
}
```

`min-height: var(--control-h)` gives the chip the control height of its theme and pointer (release 1's token), so it
meets the touch target on a phone without restating a value.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/toolbar.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/hit-area.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts`
Expected: PASS, 0 failed. No caller passes `activeTotal` yet, so every page renders as before.

- [ ] **Step 7: Commit**

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

```bash
git add frontend/src/app/ui/toolbar.ts frontend/src/app/ui/toolbar.component.scss frontend/src/app/ui/toolbar.spec.ts
git commit -m "feat(ui): toolbar chip line for hidden active filters and a row-end Clear all (v277 V277-29)"
```

### Task V277-29b: `FilterBar` retired: Trades, the gallery and the specs move to the toolbar summary

**Model:** sonnet — a component deletion that reaches a page template, a gallery demo and four specs, each edit named by its text.

Split from V277-29 (task cap). `FilterBar`'s one job, "N active / Clear all", now ends the toolbar row (V277-29), so the
component goes with its last callers in one commit: Trades passes `[activeTotal]` and `(clearedAll)` on its
`sb-toolbar`, the gallery drops the filter-bar demo (V277-31 adds the toolbar's), and the specs that mounted
`sb-filter-bar` are rewritten. `shown`/`total` ("12 of 40") go with it: only the gallery demo passed them (index
Handoff item 3). `FilterChips` and its stylesheet stay in `ui/filter-bar.ts`.

**Files:**
- Modify: `frontend/src/app/ui/filter-bar.ts` (`FilterBar` and its doc comment deleted, `Button` import dropped)
- Delete: `frontend/src/app/ui/filter-bar.filter-bar.component.scss`
- Modify: `frontend/src/app/ui/filter-bar.spec.ts`, `frontend/src/app/ui/toolbar.spec.ts` (`STYLED`), `frontend/src/app/ui/controls.spec.ts`, `frontend/src/app/workspaces/workspace-consistency.spec.ts`
- Modify: `frontend/src/app/workspaces/trades/trades.ts` (:51 import, :187 imports entry, :288 `<sb-toolbar>`, :403-408), `frontend/src/app/workspaces/trades/trades.spec.ts` (:189-195, :971, :1267)
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts` (:39 import, :237 imports entry, :437-448 panel)

**Interfaces:**
- Consumes: V277-29's `Toolbar.activeTotal`, `clearedAll`, `span.toolbar-summary` > `span.toolbar-active` +
  `button.toolbar-clear`; Trades' `store.activeFilterCount()` and `clearFilters()` (exist).
- Produces: Trades' `<sb-toolbar [controls]="toolbarControls()" [activeTotal]="store.activeFilterCount()" (clearedAll)="clearFilters()">`
  (V277-30 adds `(removed)`); `ui/filter-bar.ts` exports `FilterChip` and `FilterChips` only; no source mounts
  `sb-filter-bar`.

- [ ] **Step 1: Write the failing tests**

1. `frontend/src/app/ui/filter-bar.spec.ts`: replace everything from the first line through the end of
   `describe('FilterBar (v80 D4)', …)` (the import block, `SOURCE`, `BAR_CSS`, `CHIPS_CSS`, the `Host` component and that
   describe) with:

```ts
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';
import * as filterBarModule from './filter-bar';
import { FilterChips } from './filter-bar';
import { allSources } from './testing/all-sources';
import { componentCss, ruleBody } from './testing/component-css';
const SOURCE = readFileSync(join(process.cwd(), 'src/app/ui/filter-bar.ts'), 'utf8');
const CHIPS_CSS = componentCss('app/ui/filter-bar.ts', 'sb-filter-chips');

/* v277 §2.3 (correction 1): "N active / Clear all" ends the toolbar row
 * (toolbar.spec.ts), so the bar that only held it is gone. */
describe('filter-bar.ts after FilterBar retired (v277 §2.3)', () => {
  it('exports FilterChips and no FilterBar', () => {
    expect(Object.keys(filterBarModule)).toContain('FilterChips');
    expect(Object.keys(filterBarModule)).not.toContain('FilterBar');
  });

  it('declares and mounts sb-filter-bar nowhere', () => {
    const found = allSources()
      .filter((s) => /<sb-filter-bar\b|selector: 'sb-filter-bar'/.test(s.source))
      .map((s) => s.name);
    expect(found).toEqual([]);
  });

  it('deprecates filter chips', () => expect(SOURCE).toMatch(/Deprecated \(v80 D4\)[\s\S]*sb-segmented/));
});
```

   Then delete the whole `describe('FilterBar with nothing to say (v179 §3.3)', …)` block. The `esc`/`rule` helpers and
   the three `FilterChips` describes stay unchanged.

2. `frontend/src/app/workspaces/trades/trades.spec.ts`:
   - Replace the test `'keeps a persistent Clear-all summary now that its filters live in the toolbar'` (:189-195,
     body and comment) with:

```ts
  it('ends the toolbar row with "N active" and Clear all once a filter is on (v277 §2.3)', () => {
    const fixture = render();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('sb-filter-bar')).toBeNull();
    expect(el.querySelector('sb-toolbar > .toolbar-summary')).toBeNull();
    fixture.componentRef.setInput('ticker', 'AAPL');
    fixture.detectChanges();
    fixture.detectChanges();
    const summary = el.querySelector('sb-toolbar > .toolbar-summary')!;
    expect(summary.querySelector('.toolbar-active')!.textContent!.trim()).toBe('1 active');
    expect(summary.querySelector('.toolbar-clear')!.textContent!.trim()).toBe('Clear all');
  });
```

   - In `'keeps the scope bar to filters and scope: no destructive control in it'` (:967-974) replace
     `expect(scope.querySelector('sb-filter-bar')).toBeTruthy();` with
     `expect(scope.querySelector('sb-filter-bar')).toBeNull();`.
   - In `'removes only the window, and Clear all takes it with the rest'` (:1259-1269) replace the selector
     `'sb-filter-bar .summary button'` with `'sb-toolbar > .toolbar-summary .toolbar-clear'`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/filter-bar.spec.ts --include src/app/workspaces/trades/trades.spec.ts`
Expected: FAIL — `FilterBar` is still exported and mounted (`trades.ts`, `gallery.ts`); Trades shows no
`.toolbar-summary`.

- [ ] **Step 3: Move Trades onto the toolbar summary**

In `frontend/src/app/workspaces/trades/trades.ts`:

1. `import { FilterBar, FilterChips } from '../../ui/filter-bar';` becomes `import { FilterChips } from '../../ui/filter-bar';`
   and the `FilterBar,` line in the component's `imports` array (:187) is deleted.
2. In the `<!-- v95 C1: … -->` comment above the toolbar, after `three-key write onLaneChip already provides) still owns the chip markup; only its data and handler changed.`
   add, before `-->`, the line `v277 §2.3: "N active" and Clear all end the toolbar row whenever a filter is on.`
3. `<sb-toolbar [controls]="toolbarControls()">` becomes:

```html
      <sb-toolbar
        [controls]="toolbarControls()"
        [activeTotal]="store.activeFilterCount()"
        (clearedAll)="clearFilters()"
      >
```

4. Delete the comment `<!-- What sb-filter-bar keeps after C1: … actives. -->` and the line
   `<sb-filter-bar [activeCount]="store.activeFilterCount()" (cleared)="clearFilters()" />` below `</sb-toolbar>`.

`store.activeFilterCount()` counts the closed-at window and the opened-at range, and `clearFilters()` resets both, so
the Clear all that lists the window still takes it (`'removes only the window, and Clear all takes it with the rest'`).

- [ ] **Step 4: Delete `FilterBar`**

In `frontend/src/app/ui/filter-bar.ts`:

1. The first import becomes `import { ChangeDetectionStrategy, Component, input, output } from '@angular/core';` (unchanged)
   and `import { Button } from './button';` with its blank line is deleted (only `FilterBar` used it).
2. Delete from the doc comment `/** * The row of filter controls above a table. …` through the closing `}` of
   `export class FilterBar { … }`: the comment, the `@Component({ selector: 'sb-filter-bar', … })` decorator and the class.
   `FilterChip`, the `FilterChips` doc comment, decorator and class stay as they are.

Run: `git rm frontend/src/app/ui/filter-bar.filter-bar.component.scss`

- [ ] **Step 5: Retire the gallery demo**

In `frontend/src/app/workspaces/gallery/gallery.ts`:

1. `import { FilterBar, FilterChip, FilterChips } from '../../ui/filter-bar';` becomes
   `import { FilterChip, FilterChips } from '../../ui/filter-bar';` and the `FilterBar,` line in `imports` (:237) is deleted.
2. Delete the whole panel `<sb-panel heading="sb-filter-bar -- counts, clear, two columns in a narrow box">` …
   `</sb-panel>` (:437-448, both `<sb-filter-bar>` blocks and the `narrow-demo` div between them). The
   `sb-filter-chips` panel after it stays; `.narrow-demo` still serves the segmented and other demos.

- [ ] **Step 6: Rewrite the specs that mounted `sb-filter-bar`**

1. `frontend/src/app/ui/toolbar.spec.ts`: in `STYLED`, `'filter-bar.ts': ['sb-filter-bar', 'sb-filter-chips'],` becomes
   `'filter-bar.ts': ['sb-filter-chips'],` (`componentCss` throws for a selector no component declares). In the
   comment above `FAMILY`, `form controls, filter bar,` becomes `form controls, filter chips,`.

2. `frontend/src/app/ui/controls.spec.ts`:
   - `import { FilterBar, FilterChip, FilterChips } from './filter-bar';` becomes `import { FilterChip, FilterChips } from './filter-bar';`
     and `FilterBar,` leaves the `Host` `imports` array.
   - In the `Host` template, `<sb-filter-bar [activeCount]="activeCount()" (cleared)="onCleared()">` becomes
     `<div class="filters">` and its `</sb-filter-bar>` becomes `</div>`; the three controls inside stay in the same
     order, so every `querySelector` that takes the first `sb-select`, `sb-text-input` or `sb-checkbox` still means them.
     In the comment below it, `Placed AFTER the filter bar on purpose` becomes `Placed AFTER the filters on purpose`.
   - Delete `readonly activeCount = signal(0);`, `cleared = 0;` and the `onCleared()` method.
   - Delete the tests `'says nothing about filters when none are on'` and
     `'states how many filters are on and offers one click to clear them'` (the toolbar's summary tests in
     `toolbar.spec.ts` own that behaviour since V277-29). `'always offers a route back to unfiltered'` stays.
   - In the comment above `ownRows` (:255-258), `sb-filter-bar and sb-confirm-dialog are themselves sb-control-row consumers now, and their rows come first`
     becomes `sb-confirm-dialog is itself an sb-control-row consumer, and its rows come first`, and `would assert against the filter bar instead` becomes
     `would assert against the dialog instead`.

3. `frontend/src/app/workspaces/workspace-consistency.spec.ts`:
   - In `'uses the shared control bar wherever a page has filters (D22)'`, the filter
     `/sb-filter-bar|class="filters"/.test(s.source)` becomes `/class="filters"/.test(s.source)`, and the comment's
     `Trades dropped sb-control-bar entirely in favour of it, keeping sb-filter-bar only for the narrower "N active / Clear all" summary strip.`
     becomes `Trades dropped sb-control-bar entirely in favour of it; since v277 §2.3 the toolbar also ends its row with "N active / Clear all".`
   - `const BAR_BLOCK = /<(sb-control-bar|sb-toolbar|sb-filter-bar)\b(?![^>]*\/>)[^>]*>[\s\S]*?<\/\1>/g;` becomes
     `const BAR_BLOCK = /<(sb-control-bar|sb-toolbar)\b(?![^>]*\/>)[^>]*>[\s\S]*?<\/\1>/g;`
   - `it('reads no block out of a self-closing sb-filter-bar', …)` becomes:

```ts
  it('reads no block out of a self-closing sb-toolbar', () => {
    expect(barBlocks('<sb-toolbar [controls]="c" (clearedAll)="b()" />')).toEqual([]);
  });
```

   - In `'does not consume a self-closing bar as the opening of a later real bar'`, the list
     `['sb-control-bar', 'sb-toolbar', 'sb-filter-bar', 'sb-control-row']` becomes `['sb-control-bar', 'sb-toolbar', 'sb-control-row']`.

- [ ] **Step 7: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/filter-bar.spec.ts --include src/app/ui/toolbar.spec.ts --include src/app/ui/controls.spec.ts --include src/app/ui/hit-area.spec.ts --include src/app/ui/tokens.spec.ts --include src/app/workspaces/workspace-consistency.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts`
Expected: PASS, 0 failed. `tokens.spec.ts`'s `CONTROLS` detector still names `sb-filter-bar`; with no source holding it,
that alternative simply never matches.

Run: `git grep -n "FilterBar\b\|<sb-filter-bar\|filter-bar.filter-bar" -- frontend/src`
Expected: no output.

- [ ] **Step 8: Commit**

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

```bash
git add frontend/src/app/ui/filter-bar.ts frontend/src/app/ui/filter-bar.spec.ts frontend/src/app/ui/toolbar.spec.ts frontend/src/app/ui/controls.spec.ts frontend/src/app/workspaces/workspace-consistency.spec.ts frontend/src/app/workspaces/trades/trades.ts frontend/src/app/workspaces/trades/trades.spec.ts frontend/src/app/workspaces/gallery/gallery.ts
git commit -m "refactor(ui): retire sb-filter-bar; Trades' Clear all ends its toolbar row (v277 V277-29b)"
```

(`git rm` in Step 4 already staged the deleted stylesheet.)

# Phase 9: The toolbar callers

### Task V277-30: Trades and Watchlist toolbars: chips, removal, Clear all

**Model:** sonnet — a table-driven reset map and chip words on Trades, a reset pair on Watchlist, each pinned through the router call and the DOM.

**Files:**
- Modify: `frontend/src/app/workspaces/trades/trades.ts` (`TRADES_CONTROLS` neighbourhood :127-141, the `<sb-toolbar>` tag, `toolbarControls` / `isFilterEngaged` :1152-1175), `frontend/src/app/workspaces/trades/trades.spec.ts`
- Modify: `frontend/src/app/workspaces/watchlist/watchlist.ts` (the `<sb-toolbar>` at :226, `toolbarControls` :767-774), `frontend/src/app/workspaces/watchlist/watchlist.spec.ts`
- Not modified: `trades.store.ts` does not exist (`TradesStore` is `frontend/src/app/stores/trades.store.ts`); no per-filter
  reset is missing, since every Trades filter is a URL parameter reset through `navigate()`.

**Interfaces:**
- Consumes: V277-29's `ToolbarControl.chip`, `Toolbar.removed`; V277-29b's Trades toolbar
  (`[activeTotal]="store.activeFilterCount()"`, `(clearedAll)="clearFilters()"`); V277-26's
  `rangeSummary(from: string | null, to: string | null): string` from `frontend/src/app/ui/date-presets.ts`; in
  `trades.spec.ts`, V277-25's `render(footer?, providers: Provider[] = [])` and its `Provider`, `ViewportService`,
  `viewportStub` imports.
- Produces: `export const TRADES_FILTER_RESET: Readonly<Record<string, Readonly<Record<string, null>>>>` (filter control
  id → the URL parameters it owns); `Trades.toolbarControls` items carry `active` and `chip`;
  `Trades.onFilterRemoved(id: string): void`; Watchlist passes `[activeTotal]="activeFilters()"`,
  `(removed)="onFilterRemoved($event)"`, `(clearedAll)="clearFilters()"`; `Watchlist.onFilterRemoved(id: string): void`.

Trades hides every filter below 1024 behind More filters, so its chips carry the control's words ("Origin: Plan",
"Confidence: Lv3", "Opened: From 2026-04-01"). Watchlist's two filters (tag, symbol search) are `xs`, never hidden, so
it gets no chip words: it gains the row-end "N active · Clear all" it never had, and `onFilterRemoved` for the day a
floor rises.

- [ ] **Step 1: Write the failing tests**

1. `frontend/src/app/workspaces/trades/trades.spec.ts`: `TRADES_FILTER_RESET` joins the `./trades` import
   (`import { ROW_COUNT_NOTE, EXPORT_HINT, Trades, TRADES_CONTROLS, TRADES_FILTER_RESET } from './trades';`). Append:

```ts
describe('Trades — hidden filters as removable chips (v277 §2.3)', () => {
  const SM: Provider = { provide: ViewportService, useValue: viewportStub('sm') };
  /** At sm the row keeps status, columns and density; every filter after them is hidden. */
  function narrowWith(inputs: Record<string, string>) {
    const fixture = render(undefined, [SM]);
    for (const [key, value] of Object.entries(inputs)) fixture.componentRef.setInput(key, value);
    fixture.detectChanges();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const chips = () => [...el.querySelectorAll<HTMLButtonElement>('sb-toolbar .toolbar-chips .filter-chip')];
    return { fixture, el, chips, words: () => chips().map((c) => c.textContent!.trim()) };
  }

  it('names each hidden filter that is on, in the words its control shows', () => {
    const { words } = narrowWith({
      opened_from: '2026-04-01', ticker: 'AAPL', origin: 'plan', confidence: '3', tier: 'A', badge: 'WEAK', has_note: '1',
    });
    expect(words()).toEqual([
      'Opened: From 2026-04-01', 'Ticker: AAPL', 'Origin: Plan', 'Confidence: Lv3', 'Tier: A', 'Badge: Weak', 'Note: Has a note',
    ]);
  });

  it('counts hidden actives on More filters and every active at the row end', () => {
    const { el, words } = narrowWith({ status: 'open', strategy: 'RSI' });
    expect(words()).toEqual(['Strategy: RSI']);
    expect(el.querySelector('.toolbar-sheet-button')!.textContent!.trim()).toBe('More filters (1)');
    expect(el.querySelector('sb-toolbar > .toolbar-summary .toolbar-active')!.textContent!.trim()).toBe('2 active');
  });

  it('removes one filter from the URL with its chip and leaves the others', () => {
    const { chips } = narrowWith({ ticker: 'AAPL', strategy: 'RSI' });
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    chips().find((chip) => chip.textContent!.includes('Ticker'))!.click();
    expect(navigate.mock.lastCall).toEqual([[], { queryParams: { ticker: null, page: null }, queryParamsHandling: 'merge' }]);
  });

  it('resets the whole status lane and both date bounds as one filter each, and ignores a non-filter', () => {
    const fixture = render();
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    fixture.componentInstance.onFilterRemoved('status');
    expect(navigate.mock.lastCall![1]!.queryParams).toEqual({ status: null, outcome: null, direction: null, page: null });
    fixture.componentInstance.onFilterRemoved('dates');
    expect(navigate.mock.lastCall![1]!.queryParams).toEqual({ opened_from: null, opened_to: null, page: null });
    fixture.componentInstance.onFilterRemoved('columns');
    expect(navigate).toHaveBeenCalledTimes(2);
  });

  it('gives every filter control a reset, and Clear all resets each of them', () => {
    const notFilters = ['columns', 'density', 'export'];
    expect(Object.keys(TRADES_FILTER_RESET)).toEqual(
      TRADES_CONTROLS.map((c) => c.id).filter((id) => !notFilters.includes(id)),
    );
    const { el } = narrowWith({ ticker: 'AAPL' });
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    el.querySelector<HTMLButtonElement>('sb-toolbar > .toolbar-summary .toolbar-clear')!.click();
    expect(navigate.mock.lastCall![1]!.queryParams).toMatchObject(Object.assign({}, ...Object.values(TRADES_FILTER_RESET)));
  });
});
```

2. `frontend/src/app/workspaces/watchlist/watchlist.spec.ts`: append after `describe('Watchlist tag chips, search and freshness', …)`:

```ts
describe('Watchlist filters summary (v277 §2.3)', () => {
  const host = (f: ComponentFixture<Watchlist>) => f.nativeElement as HTMLElement;
  const summary = (f: ComponentFixture<Watchlist>) => host(f).querySelector('sb-toolbar > .toolbar-summary');
  const searchBox = (f: ComponentFixture<Watchlist>) =>
    host(f).querySelector<HTMLInputElement>('sb-toolbar input[type="search"]')!;
  const search = (f: ComponentFixture<Watchlist>, text: string) => {
    searchBox(f).value = text;
    searchBox(f).dispatchEvent(new Event('input'));
    f.detectChanges();
  };

  it('says nothing while no tag or search narrows the table', () => {
    expect(summary(render())).toBeNull();
  });

  it('counts a tag and a search, and Clear all brings every symbol back', () => {
    const f = render({ tags: { AAPL: ['Tech'] }, symbols: ['AAPL', 'XOM', 'MSFT'] });
    chip(f, 'Tech').click();
    f.detectChanges();
    search(f, 'AA');
    expect(summary(f)!.querySelector('.toolbar-active')!.textContent!.trim()).toBe('2 active');
    summary(f)!.querySelector<HTMLButtonElement>('.toolbar-clear')!.click();
    f.detectChanges();
    expect([...visibleSymbols(f)].sort()).toEqual(['AAPL', 'MSFT', 'XOM']);
    expect(summary(f)).toBeNull();
    expect(chip(f, 'All').getAttribute('aria-pressed')).toBe('true');
    expect(searchBox(f).value).toBe('');
  });

  it('resets one filter by its control id', () => {
    const f = render({ tags: { AAPL: ['Tech'] }, symbols: ['AAPL', 'XOM'] });
    chip(f, 'Tech').click();
    f.detectChanges();
    search(f, 'A');
    f.componentInstance.onFilterRemoved('tag');
    f.detectChanges();
    expect(chip(f, 'All').getAttribute('aria-pressed')).toBe('true');
    expect(summary(f)!.querySelector('.toolbar-active')!.textContent!.trim()).toBe('1 active');
    f.componentInstance.onFilterRemoved('search');
    f.detectChanges();
    expect(summary(f)).toBeNull();
  });
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/watchlist/watchlist.spec.ts`
Expected: FAIL — `TRADES_FILTER_RESET` and `onFilterRemoved` do not exist; Trades' chips read the control labels
("Ticker"); Watchlist renders no `.toolbar-summary`.

- [ ] **Step 3: Trades: reset map, chip words, removal**

In `frontend/src/app/workspaces/trades/trades.ts`:

1. Below the `./closed-window` import add `import { rangeSummary } from '../../ui/date-presets';` (skip if V277-27
   already imported it).
2. Directly after the `TRADES_CONTROLS` array add:

```ts
/** v277 §2.3: the URL parameters each filter control owns; its chip's remove
 *  resets them, and `clearFilters()` resets every one (pinned in the spec).
 *  The status lane is one filter over three parameters (`onLaneChip`). */
export const TRADES_FILTER_RESET: Readonly<Record<string, Readonly<Record<string, null>>>> = {
  status: { status: null, outcome: null, direction: null },
  dates: { opened_from: null, opened_to: null },
  ticker: { ticker: null },
  origin: { origin: null },
  strategy: { strategy: null },
  horizon: { horizon: null },
  confidence: { confidence: null },
  tier: { tier: null },
  badge: { badge: null },
  note: { has_note: null },
};

/** v277 §2.3: what a hidden filter's chip calls it (the field captions). */
const CHIP_NAME: Readonly<Record<string, string>> = {
  status: 'Status', dates: 'Opened', ticker: 'Ticker', origin: 'Origin', strategy: 'Strategy',
  horizon: 'Horizon', confidence: 'Confidence', tier: 'Tier', badge: 'Badge', note: 'Note',
};
```

3. On the toolbar tag V277-29b wrote, add `(removed)="onFilterRemoved($event)"` after `[activeTotal]="store.activeFilterCount()"`.
4. Replace `toolbarControls` with:

```ts
  protected readonly toolbarControls = computed<ToolbarControl[]>(() =>
    TRADES_CONTROLS.map((control) => ({
      ...control,
      active: this.isFilterEngaged(control.id),
      chip: this.filterChip(control.id),
    })),
  );

  /** v277 §2.3: a hidden filter's chip, "<caption>: <value in the control's words>"; null when off. */
  private filterChip(id: string): string | null {
    const value = this.filterWords(id);
    return value === null || !CHIP_NAME[id] ? null : `${CHIP_NAME[id]}: ${value}`;
  }

  private filterWords(id: string): string | null {
    const option = (options: readonly { value: string; label: string }[], value: string | undefined) =>
      value ? options.find((o) => o.value === value)?.label ?? value : null;
    switch (id) {
      case 'status': {
        const lane = this.laneSelected();
        return lane === null ? null : this.laneChips.find((c) => c.value === lane)?.label ?? lane;
      }
      case 'dates':
        return this.isFilterEngaged('dates') ? rangeSummary(this.opened_from() || null, this.opened_to() || null) : null;
      case 'ticker': return this.ticker() || null;
      case 'strategy': return this.strategy() || null;
      case 'tier': return this.tier() || null;
      case 'origin': return option(this.originOptions, this.origin());
      case 'horizon': return option(this.horizonOptions, this.horizon());
      case 'confidence': return option(this.confidenceOptions, this.confidence());
      case 'badge': return option(this.badgeOptions, this.badge());
      case 'note': return option(this.noteOptions, this.has_note());
      default: return null;
    }
  }
```

   (Tier reads its value, "Tier: A": the option label "Tier A" would say Tier twice.)
5. Above `protected clearFilters(): void {` add:

```ts
  /** v277 §2.3: a chip's remove resets that one filter, through the URL like every other filter. */
  onFilterRemoved(id: string): void {
    const reset = TRADES_FILTER_RESET[id];
    if (reset) this.navigate({ ...reset });
  }
```

`clearFilters()` is unchanged: it already resets every parameter in `TRADES_FILTER_RESET` plus `today` and the
closed-at window, which `store.activeFilterCount()` also counts.

- [ ] **Step 4: Watchlist: the summary and the resets**

In `frontend/src/app/workspaces/watchlist/watchlist.ts`:

1. `<sb-toolbar [controls]="toolbarControls()">` becomes:

```html
          <sb-toolbar
            [controls]="toolbarControls()"
            [activeTotal]="activeFilters()"
            (removed)="onFilterRemoved($event)"
            (clearedAll)="clearFilters()"
          >
```

2. Below the `toolbarControls` computed add:

```ts
  /** v277 §2.3: "N active" at the toolbar row's end -- the tag and the
   *  search, both always inline, so no chip ever names them. */
  protected readonly activeFilters = computed(() => this.toolbarControls().filter((control) => control.active).length);

  /** One filter back to its default, by toolbar control id. */
  onFilterRemoved(id: string): void {
    if (id === 'tag') this.tagFilter.set(null);
    if (id === 'search') this.symbolQuery.set('');
  }

  /** Clear all: every symbol back, the scanner untouched (view-only filters). */
  protected clearFilters(): void {
    this.onFilterRemoved('tag');
    this.onFilterRemoved('search');
  }
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/watchlist/watchlist.spec.ts --include src/app/ui/toolbar.spec.ts --include src/app/workspaces/workspace-consistency.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 6: Commit**

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

```bash
git add frontend/src/app/workspaces/trades/trades.ts frontend/src/app/workspaces/trades/trades.spec.ts frontend/src/app/workspaces/watchlist/watchlist.ts frontend/src/app/workspaces/watchlist/watchlist.spec.ts
git commit -m "feat(trades,watchlist): removable filter chips and the row-end Clear all (v277 V277-30)"
```

### Task V277-31: Research, Logs, Scan and gallery toolbars

**Model:** sonnet — Research's ledger filters gain chips and resets through its URL; Logs and Scan are pinned as filter-free; the gallery shows the pattern live.

**Files:**
- Modify: `frontend/src/app/workspaces/research/research.ts` (`<sb-toolbar>` at :113, `controls` :266-273, after `setSearch` :308-310), `frontend/src/app/workspaces/research/research.spec.ts`
- Modify: `frontend/src/app/workspaces/system/logs-tab.ts` (`LOG_CONTROLS` doc comment :24-36), `frontend/src/app/workspaces/system/logs-tab.spec.ts`
- Modify: `frontend/src/app/workspaces/system/scan-tab.ts` (`SCAN_CONTROLS` doc comment :10-17), `frontend/src/app/workspaces/system/scan-tab.spec.ts`
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts` (a panel after "Toolbar sheet -- spec §4.2", members beside `priorityToolbarControls` :1520), `frontend/src/app/workspaces/gallery/gallery.spec.ts`

**Interfaces:**
- Consumes: V277-29's `ToolbarControl.chip`, `Toolbar.activeTotal`, `removed`, `clearedAll`, `.toolbar-chips .filter-chip`,
  `.toolbar-summary .toolbar-active` / `.toolbar-clear`; Research's private `apply(patch: Partial<LedgerFilters>)` and
  `LedgerFilters` (exist; `filtersToParams` drops `''` and `[]` from the URL); `viewportStub` (`ui/testing/viewport-stub.ts`).
- Produces: `RESEARCH_FILTER_RESET: Readonly<Record<string, Partial<LedgerFilters>>>` (module constant in `research.ts`);
  Research's toolbar passes `[activeTotal]="activeFilters()"`, `(removed)="onFilterRemoved($event)"`,
  `(clearedAll)="clearFilters()"`; gallery members `filterDemoDefaults`, `filterDemo`, `filterDemoControls`,
  `filterDemoActive`, `removeFilterDemo(id: string)`.

Correction 1 puts the chips and the summary on every `sb-toolbar` with filters. Research's ledger has three
(verdict, instrument, search), the last two hidden below 1024. Logs' toolbar holds a source choice, Refresh and Raw
(its level checkboxes sit below the toolbar and already say how many lines they hide); Scan's holds three commands:
neither has a filter, so neither passes `activeTotal`, and both are pinned as such. The gallery gets a live demo with
two hidden active filters.

- [ ] **Step 1: Write the failing tests**

1. `frontend/src/app/workspaces/research/research.spec.ts`: add the imports
   `import { ViewportService } from '../../ui/breakpoints';` and
   `import { viewportStub } from '../../ui/testing/viewport-stub';`, then append:

```ts
describe('Research ledger filters as chips and Clear all (v277 §2.3)', () => {
  const SM: Provider = { provide: ViewportService, useValue: viewportStub('sm') };
  /** At sm the verdicts stay in the row; instrument and search are hidden. */
  function filtered() {
    const made = create(LEDGER, REGISTRY, [SM]);
    made.store.hydrate(filtersFromParams(convertToParamMap({ verdict: 'FAIL', instrument: 'v1', q: 'avwap' })));
    made.fixture.detectChanges();
    const el = made.fixture.nativeElement as HTMLElement;
    const chips = () => [...el.querySelectorAll<HTMLButtonElement>('sb-toolbar .toolbar-chips .filter-chip')];
    return { ...made, el, chips };
  }

  it('names the hidden instrument and search as chips, and counts all three filters', () => {
    const { el, chips } = filtered();
    expect(chips().map((chip) => chip.textContent!.trim())).toEqual(['Instrument: v1', 'Search: avwap']);
    expect(el.querySelector('.toolbar-sheet-button')!.textContent!.trim()).toBe('More filters (2)');
    expect(el.querySelector('sb-toolbar > .toolbar-summary .toolbar-active')!.textContent!.trim()).toBe('3 active');
  });

  it('removes one filter from the URL with its chip and keeps the others', async () => {
    const { fixture, router, chips } = filtered();
    chips()[0].click();
    await fixture.whenStable();
    expect(router.url).not.toContain('instrument=');
    expect(router.url).toContain('verdict=FAIL');
    expect(router.url).toContain('q=avwap');
  });

  it('clears every ledger filter from the URL in one click', async () => {
    const { fixture, router, el } = filtered();
    el.querySelector<HTMLButtonElement>('sb-toolbar > .toolbar-summary .toolbar-clear')!.click();
    await fixture.whenStable();
    expect(router.url).not.toMatch(/verdict=|instrument=|q=/);
  });

  it('shows no summary while the ledger is unfiltered', () => {
    const { fixture } = create();
    expect((fixture.nativeElement as HTMLElement).querySelector('sb-toolbar .toolbar-summary, sb-toolbar .toolbar-chips')).toBeNull();
  });
});
```

2. `frontend/src/app/workspaces/system/logs-tab.spec.ts`: append inside
   `describe('LogsTab after System moved onto sb-page (v195 Phase 4)', …)`, after its first test:

```ts
  it('holds no filter on its toolbar, so it draws no chip line and no Clear all (v277 §2.3)', async () => {
    expect(LOG_CONTROLS.some((control) => control.active || control.chip)).toBe(false);
    const { fixture, backend } = seed();
    fixture.detectChanges();
    backend.expectOne((r) => r.url === '/api/v1/system/logs').flush(payload({ content: 'started' }));
    await fixture.whenStable();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('sb-toolbar .toolbar-summary, sb-toolbar .toolbar-chips')).toBeNull();
    expect(readFileSync(join(process.cwd(), 'src/app/workspaces/system/logs-tab.ts'), 'utf8')).toContain('no filter');
  });
```

   and add `import { readFileSync } from 'node:fs';` and `import { join } from 'node:path';` at the top of the file.

3. `frontend/src/app/workspaces/system/scan-tab.spec.ts`: append inside `describe('Scan tab controls', …)`:

```ts
  it('holds commands, not filters: no active control, no Clear all (v277 §2.3)', () => {
    const src = readFileSync(join(process.cwd(), 'src/app/workspaces/system/scan-tab.ts'), 'utf8');
    expect(SCAN_CONTROLS.some((control) => control.active || control.chip)).toBe(false);
    expect(src).not.toContain('[activeTotal]');
    expect(src).not.toContain('(clearedAll)');
    expect(src).toContain('no filter');
  });
```

4. `frontend/src/app/workspaces/gallery/gallery.spec.ts`: in
   `describe('the gallery covers the v95 content-priority primitives', …)` add two rows to the `it.each` table after
   `['toolbar sheet', '.toolbar-sheet-button'],`:

```ts
    ['toolbar chip line', '.toolbar-chips .filter-chip'],
    ['toolbar Clear all', '.toolbar-summary .toolbar-clear'],
```

   and append inside the same describe (it already provides the router and the `ConnectionStore` stub):

```ts
  it('demonstrates removing a hidden filter chip and Clear all (v277 §2.3)', () => {
    const fixture = TestBed.createComponent(Gallery);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const words = () => [...el.querySelectorAll('.toolbar-chips .filter-chip')].map((c) => c.textContent!.trim());
    expect(words()).toEqual(['Strategy: RSI', 'Horizon: 4w']);
    expect(el.querySelector('.toolbar-summary .toolbar-active')!.textContent!.trim()).toBe('3 active');
    el.querySelector<HTMLButtonElement>('.toolbar-chips .filter-chip')!.click();
    fixture.detectChanges();
    expect(words()).toEqual(['Horizon: 4w']);
    el.querySelector<HTMLButtonElement>('.toolbar-summary .toolbar-clear')!.click();
    fixture.detectChanges();
    expect(el.querySelector('.toolbar-chips')).toBeNull();
    expect(el.querySelector('.toolbar-summary')).toBeNull();
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/research/research.spec.ts --include src/app/workspaces/system/logs-tab.spec.ts --include src/app/workspaces/system/scan-tab.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts`
Expected: FAIL — Research's chips read "Instrument" and "Search" and it has no summary; neither system tab's source
says "no filter"; the gallery has no chip demo.

- [ ] **Step 3: Research: chips, resets, Clear all**

In `frontend/src/app/workspaces/research/research.ts`:

1. Above the `@Component` decorator add:

```ts
/** v277 §2.3: what a ledger filter's chip remove resets, by toolbar control id. */
const RESEARCH_FILTER_RESET: Readonly<Record<string, Partial<LedgerFilters>>> = {
  verdict: { verdicts: [] },
  instrument: { instrument: '' },
  search: { search: '' },
};
```

2. `<sb-toolbar [controls]="controls()">` becomes:

```html
        <sb-toolbar
          [controls]="controls()"
          [activeTotal]="activeFilters()"
          (removed)="onFilterRemoved($event)"
          (clearedAll)="clearFilters()"
        >
```

3. Replace the `controls` computed with:

```ts
  protected readonly controls = computed<ToolbarControl[]>(() => {
    const filters = this.store.filters();
    return [
      { id: 'verdict', label: 'Verdict', active: filters.verdicts.length > 0,
        chip: filters.verdicts.length ? `Verdict: ${filters.verdicts.join(', ')}` : null },
      { id: 'instrument', label: 'Instrument', inlineFrom: 'md', active: filters.instrument !== '',
        chip: filters.instrument ? `Instrument: ${filters.instrument}` : null },
      { id: 'search', label: 'Search', inlineFrom: 'md', active: filters.search !== '',
        chip: filters.search ? `Search: ${filters.search}` : null },
    ];
  });
  /** v277 §2.3: "N active" at the toolbar row's end, inline and hidden alike. */
  protected readonly activeFilters = computed(() => this.controls().filter((control) => control.active).length);
```

4. After `setSearch(…)` add:

```ts
  /** A chip's remove: that one filter back to its default, through the URL. */
  protected onFilterRemoved(id: string): void {
    const reset = RESEARCH_FILTER_RESET[id];
    if (reset) this.apply(reset);
  }

  /** Clear all: every ledger filter off, in one URL write. */
  protected clearFilters(): void {
    this.apply({ verdicts: [], instrument: '', search: '' });
  }
```

   (`LedgerFilters` is already imported for `apply`; if it is a type-only import, the constant above uses it as a type,
   so nothing changes.)

- [ ] **Step 4: Logs and Scan say they hold no filter**

1. `frontend/src/app/workspaces/system/logs-tab.ts`: at the end of the doc comment above `LOG_CONTROLS`, before ` */`,
   add:

```text
 * None is a filter (v277 §2.3): the level checkboxes below the toolbar say
 * how many lines they hide, so this toolbar shows no filter chips and no
 * Clear all.
```

2. `frontend/src/app/workspaces/system/scan-tab.ts`: at the end of the doc comment above `SCAN_CONTROLS`, before ` */`,
   add:

```text
 * Commands, no filter (v277 §2.3): nothing here is `active`, so the toolbar
 * shows no filter chips and no Clear all.
```

- [ ] **Step 5: The gallery demo**

In `frontend/src/app/workspaces/gallery/gallery.ts`:

1. Add `import { Viewport } from '../../ui/breakpoints';` beside the other `../../ui/` imports.
2. After the `</sb-panel>` that closes `<sb-panel heading="Toolbar sheet -- spec §4.2">` insert:

```html
    <sb-panel heading="Toolbar filters -- More filters (n), removable chips, N active and Clear all (v277 §2.3)">
      <p class="section-help">
        A hidden filter that is on shows as a chip under the row; removing the
        chip turns it off. "N active" and Clear all end the row whenever any
        filter is on, inline or hidden.
      </p>
      <sb-toolbar
        [controls]="filterDemoControls()"
        [viewportAt]="'xs'"
        [activeTotal]="filterDemoActive()"
        (removed)="removeFilterDemo($event)"
        (clearedAll)="filterDemo.set({})"
      >
        <sb-field slot="ticker" label="Ticker" size="l">
          <sb-text-input placeholder="AAPL" [value]="filterDemo()['ticker'] ?? ''" />
        </sb-field>
        <sb-field slot="strategy" label="Strategy" size="m">
          <sb-text-input placeholder="RSI" [value]="filterDemo()['strategy'] ?? ''" />
        </sb-field>
        <sb-field slot="horizon" label="Horizon" size="s">
          <sb-text-input placeholder="4w" [value]="filterDemo()['horizon'] ?? ''" />
        </sb-field>
      </sb-toolbar>
      <button sb-button variant="ghost" type="button" (click)="filterDemo.set(filterDemoDefaults)">Turn the demo filters back on</button>
    </sb-panel>
```

3. After `priorityToolbarControls` add:

```ts
  /** v277 §2.3 demo: the filters that are on, by control id. */
  protected readonly filterDemoDefaults: Readonly<Record<string, string>> = { ticker: 'AAPL', strategy: 'RSI', horizon: '4w' };
  protected readonly filterDemo = signal<Readonly<Record<string, string>>>(this.filterDemoDefaults);
  /** Ticker stays inline; Strategy and Horizon hide below lg, as on a phone. */
  protected readonly filterDemoControls = computed<ToolbarControl[]>(() => {
    const on = this.filterDemo();
    const control = (id: string, label: string, inlineFrom: Viewport): ToolbarControl => ({
      id, label, inlineFrom, active: id in on, chip: id in on ? `${label}: ${on[id]}` : null,
    });
    return [control('ticker', 'Ticker', 'xs'), control('strategy', 'Strategy', 'lg'), control('horizon', 'Horizon', 'lg')];
  });
  protected readonly filterDemoActive = computed(() => Object.keys(this.filterDemo()).length);
  protected removeFilterDemo(id: string): void {
    this.filterDemo.set(Object.fromEntries(Object.entries(this.filterDemo()).filter(([key]) => key !== id)));
  }
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/workspaces/research/research.spec.ts --include src/app/workspaces/system/logs-tab.spec.ts --include src/app/workspaces/system/scan-tab.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/ui/toolbar.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 7: Commit**

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

```bash
git add frontend/src/app/workspaces/research/research.ts frontend/src/app/workspaces/research/research.spec.ts frontend/src/app/workspaces/system/logs-tab.ts frontend/src/app/workspaces/system/logs-tab.spec.ts frontend/src/app/workspaces/system/scan-tab.ts frontend/src/app/workspaces/system/scan-tab.spec.ts frontend/src/app/workspaces/gallery/gallery.ts frontend/src/app/workspaces/gallery/gallery.spec.ts
git commit -m "feat(research,gallery): filter chips and Clear all on every toolbar with filters (v277 V277-31)"
```

