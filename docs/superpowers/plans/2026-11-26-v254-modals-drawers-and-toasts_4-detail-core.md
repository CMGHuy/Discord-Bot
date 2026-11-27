# v254 Part 4 — Detail core: `SelectionModel`, the drawer stepper, `sb-split-host`, the divider

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v254-modals-drawers-and-toasts-design.md](../specs/2026-11-26-v254-modals-drawers-and-toasts-design.md) (§1.1, §1.2, §1.4, §1.5)
**Index:** [2026-11-26-v254-modals-drawers-and-toasts_0-index.md](2026-11-26-v254-modals-drawers-and-toasts_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Review Focus` (2, 3, 5), `## Parallelisation`, the task ledger and the `## Handoff` decisions (10, 11, 12, 13 above all) bind every task below.

Tasks V254-11, V254-11b (split past 20 KB) and V254-12 here; V254-13 is in
`_4b-split-divider.md` (this file would pass 1500 lines). Run strictly in id order, after V254-9/V254-9b
(which put `OverlayStateService.sheetDragging` into the Drawer's touch
handlers in `ui/layout.ts`; keep every one of those lines) and before
V254-14 (the shell reads `SplitLayoutService.foldLive`) and V254-15 (the
data table embeds `sb-split-host`).

Every frontend path is the **post-v252/v253** form: `ui/layout.ts` keeps its
inline template and reads the Drawer's styles from
`ui/layout.drawer.component.scss`; specs read compiled CSS through
`componentCss('app/ui/layout.ts', 'sb-drawer')` (path relative to
`frontend/src/`); `MotionService` exposes `animate()` only and tests call
`provideMotion(false)` (V253-4; main's `provideMotion('off')` is gone).
V254-2 gives `ViewportService.finePointer` and
`viewportStub(viewport, { finePointer })` (`ui/testing/viewport-stub.ts`).
Line numbers quoted from `main` shift after v252/v253: find code by its text.
`--control-h` is 28px on a fine pointer and **44px** under
`(pointer: coarse), (max-width: 1023px)` (`_tokens.scss`), `--hit-min` 24/44
the same way, so a control sized by them is 44px on touch with no media query
of its own.

Frontend specs run with
`node frontend/scripts/ng-test.mjs frontend --include <spec>` (path relative to
`frontend/`). No task runs the full suite or the whole frontend run; CI does.
jsdom has no layout: `getBoundingClientRect`, `scrollWidth` and
`clientWidth` are stubbed per element with `Object.defineProperty`, and
`ResizeObserver` with `vi.stubGlobal` (the pattern `ui/layout.spec.ts`'s
tab-bar describe already uses).

# Phase 4 — Detail core

### Task V254-11: `SelectionModel`, the step-key rule, the fold claim

**Model:** sonnet — two small state classes and one pure DOM predicate, each with a fixed contract spelled out below.

Split from the ledger's V254-11 (past 20 KB): this task builds the state and
the key-ownership rule, plus V254-12's `SplitLayoutService` (moved here to
keep V254-12 under the cap; same file, same contract); **V254-11b** puts the
stepper into `sb-drawer`.

**Files:**
- Create: `frontend/src/app/ui/selection.ts`, `frontend/src/app/ui/selection.spec.ts`
- Modify: `frontend/src/app/ui/layout.ts` (module level only: `DrawerStepper`, `isStepKeyTarget`; class `Drawer` untouched here)
- Modify: `frontend/src/app/ui/layout.spec.ts` (one new describe; every existing case unchanged)
- Create: `frontend/src/app/ui/split-layout.service.ts`, `frontend/src/app/ui/split-layout.service.spec.ts` (ledger: V254-12)

**Interfaces:**
- Consumes: nothing new.
- Produces:
  - `ui/selection.ts`: `class SelectionModel { constructor(ids: Signal<readonly string[]>); readonly ids; readonly selected: WritableSignal<string | null>; readonly vanished: Signal<boolean>; readonly hasPrev: Signal<boolean>; readonly hasNext: Signal<boolean>; readonly stepper: Signal<DrawerStepper>; select(id: string): void; next(): void; prev(): void; clear(): void }`. Works outside an injection context (plain `new`).
  - `ui/layout.ts`: `export interface DrawerStepper { hasPrev: boolean; hasNext: boolean }`; `export function isStepKeyTarget(target: EventTarget | null): boolean`. V254-11b's Drawer key handler calls it (V254-15's grid handler does not: index Handoff 23).
  - `SplitLayoutService` (`ui/split-layout.service.ts`, providedIn root): `foldLive: Signal<boolean>` (true while any owner claims), `claim(owner: object): void`, `release(owner: object): void`. V254-12 claims it; V254-14 folds the live column on it.

Semantics (index Handoff 12, 13):

- `vanished` is `selected !== null && !ids().includes(selected)`. The model
  remembers the selected id's **last index seen**. `next()` from a vanished
  id selects `ids()[last]` (the row that slid into its place), `prev()`
  selects `ids()[min(last, length) - 1]`; from a present id they select
  `index ± 1`. Out of range means `hasNext`/`hasPrev` false and the call is a
  no-op. If the id comes back, `vanished` clears by itself.
- `isStepKeyTarget(target)` answers "does this arrow key belong to the
  target itself?": `true` for `input`, `textarea`, `select`, an editable
  element, an ARIA widget that owns arrows (`slider`, `tab`, `radio`,
  `option`, `gridcell`, `separator`), or anything inside an element that
  scrolls horizontally (`overflow-x` `auto`/`scroll` and
  `scrollWidth > clientWidth`), up to the enclosing `dialog`. Callers step
  only when it returns `false`.

- [ ] **Step 1: Write the failing `SelectionModel` spec**

`frontend/src/app/ui/selection.spec.ts`:

```ts
import { signal } from '@angular/core';
import { describe, expect, it } from 'vitest';

import { SelectionModel } from './selection';

function model(ids: string[] = ['a', 'b', 'c', 'd']) {
  const list = signal<readonly string[]>(ids);
  return { list, sel: new SelectionModel(list) };
}

describe('SelectionModel (spec v254 §1.1, §1.4)', () => {
  it('starts empty with nothing to step to', () => {
    const { sel } = model();
    expect(sel.selected()).toBeNull();
    expect([sel.vanished(), sel.hasPrev(), sel.hasNext()]).toEqual([false, false, false]);
    expect(sel.stepper()).toEqual({ hasPrev: false, hasNext: false });
    sel.next();
    sel.prev();
    expect(sel.selected()).toBeNull();
  });

  it('steps forward and back and stops at the ends', () => {
    const { sel } = model();
    sel.select('a');
    expect(sel.stepper()).toEqual({ hasPrev: false, hasNext: true });
    sel.prev();
    expect(sel.selected()).toBe('a');
    sel.next();
    sel.next();
    sel.next();
    expect(sel.selected()).toBe('d');
    expect(sel.stepper()).toEqual({ hasPrev: true, hasNext: false });
    sel.next();
    expect(sel.selected()).toBe('d');
    sel.prev();
    expect(sel.selected()).toBe('c');
  });

  it('clears', () => {
    const { sel } = model();
    sel.select('b');
    sel.clear();
    expect(sel.selected()).toBeNull();
    expect(sel.hasNext()).toBe(false);
  });

  it('reports a vanished selection and steps on to the row that took its place', () => {
    const { list, sel } = model();
    sel.select('b');
    list.set(['a', 'c', 'd']);
    expect(sel.vanished()).toBe(true);
    expect(sel.stepper()).toEqual({ hasPrev: true, hasNext: true });
    sel.next();
    expect(sel.selected()).toBe('c');
    expect(sel.vanished()).toBe(false);
  });

  it('steps back from a vanished selection to the row before it', () => {
    const { list, sel } = model();
    sel.select('c');
    list.set(['a', 'b', 'd']);
    sel.prev();
    expect(sel.selected()).toBe('b');
  });

  it('has nowhere forward when the vanished row was the last and the list shrank', () => {
    const { list, sel } = model();
    sel.select('d');
    list.set(['a']);
    expect(sel.hasNext()).toBe(false);
    expect(sel.hasPrev()).toBe(true);
    sel.prev();
    expect(sel.selected()).toBe('a');
  });

  it('has nothing to step to when the list empties under a selection', () => {
    const { list, sel } = model();
    sel.select('a');
    list.set([]);
    expect([sel.vanished(), sel.hasPrev(), sel.hasNext()]).toEqual([true, false, false]);
  });

  it('recovers when the vanished id returns', () => {
    const { list, sel } = model();
    sel.select('b');
    list.set(['a', 'c']);
    expect(sel.vanished()).toBe(true);
    list.set(['c', 'a', 'b']);
    expect(sel.vanished()).toBe(false);
    expect(sel.selected()).toBe('b');
    expect(sel.stepper()).toEqual({ hasPrev: true, hasNext: false });
  });

  it('treats an id that was never in the list as vanished with no steps', () => {
    const { sel } = model();
    sel.select('zz');
    expect([sel.vanished(), sel.hasPrev(), sel.hasNext()]).toEqual([true, false, false]);
  });
});
```

- [ ] **Step 2: Write the failing `isStepKeyTarget` cases**

`frontend/src/app/ui/layout.spec.ts`: add `isStepKeyTarget` to the `./layout`
import and append:

```ts
describe('isStepKeyTarget (spec v254 §1.2, index Handoff 12)', () => {
  let root: HTMLElement;
  const make = (html: string) => {
    root = document.createElement('dialog');
    root.innerHTML = html;
    document.body.append(root);
    return (selector: string) => root.querySelector(selector)!;
  };
  afterEach(() => root?.remove());

  it('is false for nothing, the document and plain content', () => {
    const at = make('<p class="p">Body</p>');
    expect([isStepKeyTarget(null), isStepKeyTarget(document), isStepKeyTarget(at('.p'))]).toEqual([false, false, false]);
  });

  it('is true for fields, editables and arrow-owning widgets, inner nodes included', () => {
    const at = make(`
      <input class="field" /><textarea class="area"></textarea><select class="pick"><option>1</option></select>
      <div class="editable" contenteditable="true"><b class="inner">x</b></div>
      <div role="tablist"><button role="tab" class="tab">A</button></div>
      <div role="slider" class="slider" tabindex="0"></div>`);
    for (const selector of ['.field', '.area', '.pick', '.editable', '.inner', '.tab', '.slider']) {
      expect(isStepKeyTarget(at(selector)), selector).toBe(true);
    }
  });

  it('is false inside a contenteditable="false" island', () => {
    const at = make('<div contenteditable="false"><span class="s">x</span></div>');
    expect(isStepKeyTarget(at('.s'))).toBe(false);
  });

  it('is true inside a sideways scroller that overflows, false when it fits', () => {
    const at = make('<div class="scroller" style="overflow-x: auto"><span class="cell">wide</span></div>');
    const scroller = at('.scroller');
    Object.defineProperty(scroller, 'clientWidth', { configurable: true, value: 300 });
    Object.defineProperty(scroller, 'scrollWidth', { configurable: true, value: 900 });
    expect(isStepKeyTarget(at('.cell'))).toBe(true);
    Object.defineProperty(scroller, 'scrollWidth', { configurable: true, value: 300 });
    expect(isStepKeyTarget(at('.cell'))).toBe(false);
  });

  it('stops at the dialog: a scroller outside it does not count', () => {
    const outer = document.createElement('div');
    outer.style.overflowX = 'auto';
    Object.defineProperty(outer, 'clientWidth', { value: 300 });
    Object.defineProperty(outer, 'scrollWidth', { value: 900 });
    const at = make('<p class="p">Body</p>');
    outer.append(root);
    document.body.append(outer);
    expect(isStepKeyTarget(at('.p'))).toBe(false);
    outer.remove();
  });
});
```

(`afterEach` joins the `vitest` import if the file lacks it.)

- [ ] **Step 2b: Write the failing `SplitLayoutService` spec**

`frontend/src/app/ui/split-layout.service.spec.ts`:

```ts
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { SplitLayoutService } from './split-layout.service';

describe('SplitLayoutService (spec v254 §1.2)', () => {
  it('folds while any owner claims, and only then', () => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const layout = TestBed.inject(SplitLayoutService);
    const a = {};
    const b = {};
    expect(layout.foldLive()).toBe(false);
    layout.claim(a);
    layout.claim(a);
    layout.claim(b);
    expect(layout.foldLive()).toBe(true);
    layout.release(a);
    expect(layout.foldLive()).toBe(true);
    layout.release(b);
    layout.release({});
    expect(layout.foldLive()).toBe(false);
  });
});
```

- [ ] **Step 3: Run them to see them fail**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/selection.spec.ts --include src/app/ui/layout.spec.ts \n  --include src/app/ui/split-layout.service.spec.ts
```
Expected: FAIL — `./selection` and `./split-layout.service` missing; `isStepKeyTarget` not exported.

- [ ] **Step 4: Implement `DrawerStepper` and `isStepKeyTarget`**

`frontend/src/app/ui/layout.ts`, above the doc comment of `sb-drawer`:

```ts
/** What the drawer's ‹ › may do (spec v254 §1.1); `null` draws no stepper. */
export interface DrawerStepper { hasPrev: boolean; hasNext: boolean }

/** Elements that own ←/→ themselves: typing, choosing, tabs, sliders, grids. */
const OWNS_ARROWS = 'input, textarea, select, [contenteditable]:not([contenteditable="false"]), '
  + '[role="slider"], [role="tab"], [role="radio"], [role="option"], [role="gridcell"], [role="separator"]';

function scrollsSideways(element: Element): boolean {
  const overflow = getComputedStyle(element).overflowX;
  return (overflow === 'auto' || overflow === 'scroll') && element.scrollWidth > element.clientWidth;
}

/** True when an arrow key from `target` belongs to the target itself (a field,
 *  an ARIA widget, or a sideways scroller up to the dialog), so a stepper
 *  must not act on it (index Handoff 12, Review Focus 5). */
export function isStepKeyTarget(target: EventTarget | null): boolean {
  if (!(target instanceof Element)) return false;
  if (target.closest(OWNS_ARROWS)) return true;
  for (let node: Element | null = target; node && node.tagName !== 'DIALOG'; node = node.parentElement) {
    if (scrollsSideways(node)) return true;
  }
  return false;
}
```

`closest` on an element inside `contenteditable="false"` within an editable
parent still matches the parent; that nesting does not occur in this app's
drawers, and the case above pins the plain island.

- [ ] **Step 5: Implement `SelectionModel`**

`frontend/src/app/ui/selection.ts`:

```ts
import { Signal, computed, linkedSignal, signal } from '@angular/core';

import type { DrawerStepper } from './layout';

/**
 * The selection a list and its detail share (spec v254 §1.1). A page makes
 * one over its rows' ids; the table highlights `selected`, the detail shows
 * it, the drawer's ‹ › and the split view's ↑/↓ move it.
 *
 * A selected id that drops out of `ids` (filtered, closed, refreshed away)
 * stays selected and reads as `vanished` (§1.4): the detail says so, and
 * stepping carries on from the last index the id was seen at. If the id
 * comes back, `vanished` clears by itself (index Handoff 13).
 */
export class SelectionModel {
  readonly selected = signal<string | null>(null);

  /** Where the selected id is, or was when it was last seen; -1 when never seen. */
  private readonly lastIndex = linkedSignal<{ ids: readonly string[]; id: string | null }, number>({
    source: () => ({ ids: this.ids(), id: this.selected() }),
    computation: ({ ids, id }, previous) => {
      const index = id === null ? -1 : ids.indexOf(id);
      if (index >= 0 || id === null) return index;
      return previous !== undefined && previous.source.id === id ? previous.value : -1;
    },
  });

  readonly vanished = computed(() => {
    const id = this.selected();
    return id !== null && !this.ids().includes(id);
  });
  private readonly nextIndex = computed(() => (this.vanished() ? this.lastIndex() : this.lastIndex() + 1));
  private readonly prevIndex = computed(() =>
    this.vanished() ? Math.min(this.lastIndex(), this.ids().length) - 1 : this.lastIndex() - 1);

  readonly hasNext = computed(() => this.inRange(this.nextIndex()));
  readonly hasPrev = computed(() => this.inRange(this.prevIndex()));
  readonly stepper = computed<DrawerStepper>(() => ({ hasPrev: this.hasPrev(), hasNext: this.hasNext() }));

  constructor(readonly ids: Signal<readonly string[]>) {}

  select(id: string): void {
    this.selected.set(id);
    this.lastIndex(); // read now, so a later vanish remembers this index
  }

  next(): void {
    if (this.hasNext()) this.select(this.ids()[this.nextIndex()]);
  }

  prev(): void {
    if (this.hasPrev()) this.select(this.ids()[this.prevIndex()]);
  }

  clear(): void {
    this.selected.set(null);
  }

  private inRange(index: number): boolean {
    return this.selected() !== null && this.lastIndex() >= 0 && index >= 0 && index < this.ids().length;
  }
}
```

`import type` keeps the runtime graph acyclic (`layout.ts` never imports
`selection.ts`). The detail reads `vanished` while it is open, which keeps
the remembered index current as the list refreshes.

- [ ] **Step 5b: Implement `SplitLayoutService`**

`frontend/src/app/ui/split-layout.service.ts`:

```ts
import { Injectable, computed, signal } from '@angular/core';

/**
 * Who needs the live column folded (spec v254 §1.2): a split detail open at
 * 1440-1919 claims it; the shell folds the column to its 56px strip while any
 * claim stands (V254-14). Owners, not a counter, so a double claim or a stray
 * release can never leave the column stuck.
 */
@Injectable({ providedIn: 'root' })
export class SplitLayoutService {
  private readonly owners = signal<ReadonlySet<object>>(new Set());
  readonly foldLive = computed(() => this.owners().size > 0);

  claim(owner: object): void {
    if (!this.owners().has(owner)) this.owners.update((set) => new Set([...set, owner]));
  }

  release(owner: object): void {
    if (this.owners().has(owner)) this.owners.update((set) => new Set([...set].filter((o) => o !== owner)));
  }
}
```

- [ ] **Step 6: Run the specs to see them pass**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/selection.spec.ts --include src/app/ui/layout.spec.ts \n  --include src/app/ui/split-layout.service.spec.ts
```
Expected: PASS, every pre-existing `layout.spec.ts` case unchanged.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/ui/selection.ts frontend/src/app/ui/selection.spec.ts
git commit -m "feat(ui): SelectionModel shared by a list and its detail, with vanished-row stepping (V254-11)"
git add frontend/src/app/ui/layout.ts frontend/src/app/ui/layout.spec.ts
git commit -m "feat(ui): isStepKeyTarget, the rule for arrow keys a field or scroller owns (V254-11)"
git add frontend/src/app/ui/split-layout.service.ts frontend/src/app/ui/split-layout.service.spec.ts
git commit -m "feat(ui): SplitLayoutService, the claim that folds the live column (V254-11)"
```

### Task V254-11b: The drawer stepper: ‹ ›, ←/→, the 44px grab area

**Model:** sonnet — an additive input/output pair and one key handler on the existing Drawer, with the CSS budget measured first; no design choice left open.

Second half of the ledger's V254-11 (split past 20 KB). Runs right after
V254-11, before V254-12.

**Files:**
- Modify: `frontend/src/app/ui/layout.ts` (class `Drawer`: `stepper`, `prev`, `next`, `onKeydown`; template: stepper buttons, `.grab` around `.drag-handle`)
- Modify (v252 creates it): `frontend/src/app/ui/layout.drawer.component.scss`
- Modify: `frontend/src/app/ui/layout.spec.ts` (two new describes; every existing case unchanged)
- Modify: `frontend/src/app/ui/controls.spec.ts` (one new describe: a `SelectionModel` driving a stepped drawer)

**Interfaces:**
- Consumes: V254-11 `DrawerStepper`, `isStepKeyTarget` (`ui/layout.ts`), `SelectionModel` (`ui/selection.ts`); V254-9 `OverlayStateService` lines in `Drawer` (left as they are); `Icon` names `collapse` (left chevron) and `expand` (right chevron) from `ui/icon.ts`; v252 `componentCss`.
- Produces:
  - `Drawer.stepper = input<DrawerStepper | null>(null)`; `Drawer.prev = output<void>()`, `Drawer.next = output<void>()`. Header buttons `button.step.step-prev` (`aria-label="Previous"`) and `button.step.step-next` (`aria-label="Next"`) inside `span.stepper`, between the `[drawer-header]` slot and `button.close`; disabled when that direction is unavailable. V254-12 binds them to `SelectionModel`.
  - ←/→ step while focus is in the drawer, unless `isStepKeyTarget(event.target)`, a modifier is held, no stepper is set, the direction is unavailable or the drawer is closing.
  - The phone sheet's grab handle: `div.grab` (aria-hidden, `min-height: var(--hit-min)` = 44px on a phone) wrapping today's `div.drag-handle`. V254-18's `TARGET_SELECTORS` names `sb-drawer .grab`.

- [ ] **Step 1: Write the failing Drawer cases**

`frontend/src/app/ui/layout.spec.ts`: add `DrawerStepper` to the `./layout`
import, and `componentCss` from `./testing/component-css` if v252 did not
already import it. Append:

```ts
@Component({
  imports: [Drawer],
  template: `
    <sb-drawer [open]="true" heading="AAPL" [stepper]="stepper()" (prev)="onPrev()" (next)="onNext()">
      <span drawer-header class="mark">Paper trade</span>
      <input class="field" />
      <p class="content">Body</p>
    </sb-drawer>
  `,
})
class StepperHost {
  readonly stepper = signal<DrawerStepper | null>({ hasPrev: true, hasNext: true });
  prevs = 0;
  nexts = 0;
  onPrev(): void { this.prevs += 1; }
  onNext(): void { this.nexts += 1; }
}

describe('sb-drawer stepper (spec v254 §1.1)', () => {
  let fixture: ComponentFixture<StepperHost>;
  const q = <T extends Element>(selector: string) => (fixture.nativeElement as HTMLElement).querySelector<T>(selector);
  const key = (selector: string, k: string, init: KeyboardEventInit = {}) => {
    const event = new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true, ...init });
    q(selector)!.dispatchEvent(event);
    return event;
  };
  const counts = () => [fixture.componentInstance.prevs, fixture.componentInstance.nexts];

  beforeEach(() => {
    installDialogPolyfill();
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), provideMotion(false)] });
    fixture = TestBed.createComponent(StepperHost);
    fixture.detectChanges();
  });

  it('draws ‹ › between the header slot and Close, named Previous and Next', () => {
    const header = q('sb-drawer header')!;
    const order = [...header.children].map((child) => child.className.split(' ')[0] || child.tagName.toLowerCase());
    expect(order).toEqual(['h2', 'mark', 'stepper', 'close']);
    expect(q('button.step-prev')!.getAttribute('aria-label')).toBe('Previous');
    expect(q('button.step-next')!.getAttribute('aria-label')).toBe('Next');
    expect(q('button.step-prev')!.getAttribute('type')).toBe('button');
    expect(q('button.step-prev sb-icon')).not.toBeNull();
  });

  it('emits prev and next on click and disables a missing direction', () => {
    q<HTMLButtonElement>('button.step-prev')!.click();
    q<HTMLButtonElement>('button.step-next')!.click();
    expect(counts()).toEqual([1, 1]);
    fixture.componentInstance.stepper.set({ hasPrev: false, hasNext: true });
    fixture.detectChanges();
    expect(q<HTMLButtonElement>('button.step-prev')!.disabled).toBe(true);
    expect(q<HTMLButtonElement>('button.step-next')!.disabled).toBe(false);
  });

  it('renders no stepper and steps nothing without the input', () => {
    fixture.componentInstance.stepper.set(null);
    fixture.detectChanges();
    expect(q('sb-drawer .stepper')).toBeNull();
    expect(key('.content', 'ArrowRight').defaultPrevented).toBe(false);
    expect(counts()).toEqual([0, 0]);
  });

  it('steps on ← and → from the drawer body and owns the key', () => {
    expect(key('.content', 'ArrowLeft').defaultPrevented).toBe(true);
    expect(key('.content', 'ArrowRight').defaultPrevented).toBe(true);
    expect(counts()).toEqual([1, 1]);
  });

  it('leaves the key alone at an end, with a modifier held, or for other keys', () => {
    fixture.componentInstance.stepper.set({ hasPrev: false, hasNext: true });
    fixture.detectChanges();
    expect(key('.content', 'ArrowLeft').defaultPrevented).toBe(false);
    for (const mod of ['altKey', 'ctrlKey', 'metaKey', 'shiftKey']) key('.content', 'ArrowRight', { [mod]: true });
    key('.content', 'ArrowDown');
    expect(counts()).toEqual([0, 0]);
  });

  it('ignores arrow keys from a form field (isStepKeyTarget)', () => {
    expect(key('.field', 'ArrowLeft').defaultPrevented).toBe(false);
    expect(key('.field', 'ArrowRight').defaultPrevented).toBe(false);
    expect(counts()).toEqual([0, 0]);
  });
});

describe('sb-drawer stepper and grab handle styles (spec v254 §1.1, Tests)', () => {
  const css = () => componentCss('app/ui/layout.ts', 'sb-drawer').replace(/\s+/g, ' ');

  it('sizes ‹ › like Close: 44px on touch through --control-h', () => {
    expect(css()).toMatch(/\.step \{[^}]*min-width: var\(--control-h\);[^}]*min-height: var\(--control-h\)/);
    expect(css()).toMatch(/\.stepper \{[^}]*margin-left: auto/);
    expect(css()).toMatch(/\.stepper ~ \.close \{[^}]*margin-left: 0/);
  });

  it('gives the phone sheet a 44px grab area around the 4px handle', () => {
    expect(css()).toMatch(/\.grab \{[^}]*display: none/);
    const phone = css().split('@media (max-width: 639px)').slice(1).join(' ');
    expect(phone).toMatch(/\.grab \{[^}]*display: flex;[^}]*min-height: var\(--hit-min\)/);
  });

  it('keeps the handle inside the grab area', () => {
    installDialogPolyfill();
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), provideMotion(false)] });
    const fixture = TestBed.createComponent(DrawerSlotHost);
    fixture.detectChanges();
    const grab = (fixture.nativeElement as HTMLElement).querySelector('sb-drawer .grab')!;
    expect(grab.getAttribute('aria-hidden')).toBe('true');
    expect(grab.querySelector(':scope > .drag-handle')).not.toBeNull();
  });
});
```

If a post-v252 case in `layout.spec.ts` asserts `.drag-handle` is a direct
child of `.drawer-content`, change only that selector to
`.drawer-content > .grab > .drag-handle`; no geometry assertion changes.

- [ ] **Step 2: Write the failing integration case**

`frontend/src/app/ui/controls.spec.ts` — import `SelectionModel` from
`./selection` and append:

```ts
@Component({
  imports: [Drawer],
  template: `
    <sb-drawer [open]="sel.selected() !== null" [heading]="sel.selected() ?? ''" [stepper]="sel.stepper()"
      (prev)="sel.prev()" (next)="sel.next()" (closed)="sel.clear()">
      <p class="content">{{ sel.selected() }}</p>
    </sb-drawer>
  `,
})
class SteppedHost {
  readonly ids = signal<readonly string[]>(['AAPL', 'MSFT', 'NVDA']);
  readonly sel = new SelectionModel(this.ids);
}

describe('a SelectionModel drives a stepped drawer (spec v254 §1.1)', () => {
  it('walks the list with ‹ › and ←/→ and closes back to no selection', () => {
    installDialogPolyfill();
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), provideMotion(false)] });
    const fixture = TestBed.createComponent(SteppedHost);
    const el = fixture.nativeElement as HTMLElement;
    const heading = () => el.querySelector('sb-drawer h2')!.textContent!.trim();
    fixture.componentInstance.sel.select('AAPL');
    fixture.detectChanges();
    expect(el.querySelector<HTMLButtonElement>('.step-prev')!.disabled).toBe(true);
    el.querySelector<HTMLButtonElement>('.step-next')!.click();
    fixture.detectChanges();
    expect(heading()).toBe('MSFT');
    el.querySelector('.content')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }));
    fixture.detectChanges();
    expect(heading()).toBe('NVDA');
    expect(el.querySelector<HTMLButtonElement>('.step-next')!.disabled).toBe(true);
    el.querySelector<HTMLButtonElement>('sb-drawer .close')!.click();
    fixture.detectChanges();
    expect(fixture.componentInstance.sel.selected()).toBeNull();
  });
});
```

(`Drawer`, `provideMotion` and `installDialogPolyfill` are already imported
there; `provideMotion(false)` is the post-V253-4 form.)

- [ ] **Step 3: Run them to see them fail**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/layout.spec.ts --include src/app/ui/controls.spec.ts
```
Expected: FAIL — `stepper` is not an input of `sb-drawer`; no `.stepper`, no `.grab`.

- [ ] **Step 4: Implement the stepper in `Drawer`**

`frontend/src/app/ui/layout.ts`, beside V254-11's `isStepKeyTarget`:

```ts
const STEP_KEYS: Readonly<Record<string, 'prev' | 'next'>> = { ArrowLeft: 'prev', ArrowRight: 'next' };
```

In the `sb-drawer` template: add `(keydown)="onKeydown($event)"` to the
`<dialog>`; replace `<div class="drag-handle" aria-hidden="true"></div>` with
`<div class="grab" aria-hidden="true"><div class="drag-handle"></div></div>`;
between `<ng-content select="[drawer-header]" />` and the close button insert:

```html
@if (stepper(); as step) {
  <span class="stepper">
    <button type="button" class="step step-prev" aria-label="Previous" [disabled]="!step.hasPrev" (click)="prev.emit()"><sb-icon name="collapse" title="" /></button>
    <button type="button" class="step step-next" aria-label="Next" [disabled]="!step.hasNext" (click)="next.emit()"><sb-icon name="expand" title="" /></button>
  </span>
}
```

In `class Drawer`, after `closed`:

```ts
  readonly stepper = input<DrawerStepper | null>(null);
  readonly prev = output<void>();
  readonly next = output<void>();

  /** ←/→ step while focus is anywhere in the drawer, unless the key is the target's own. */
  protected onKeydown(event: KeyboardEvent): void {
    const step = this.stepper();
    const direction = STEP_KEYS[event.key];
    if (!step || !direction || this.closing()) return;
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    if (isStepKeyTarget(event.target)) return;
    if (direction === 'prev' ? !step.hasPrev : !step.hasNext) return;
    event.preventDefault();
    (direction === 'prev' ? this.prev : this.next).emit();
  }
```

Extend the class doc comment: "`stepper` adds ‹ › to the header and binds
←/→ (v254 §1.1); there is no swipe-to-step (§1.4)." Nothing else changes;
V254-9's `overlay.sheetDragging` lines stay.

- [ ] **Step 5: Measure the budget, then add the CSS**

```bash
node -e "const s=require('./frontend/node_modules/sass');console.log(s.compile('frontend/src/app/ui/layout.drawer.component.scss',{loadPaths:['frontend/src/styles'],style:'compressed'}).css.length)"
```
Record the figure. Append to `frontend/src/app/ui/layout.drawer.component.scss`
after the `.close:hover` rule (leave every existing rule and media block as
it is):

```scss
/* v254 §1.1: ‹ › sit before Close at Close's size (44px on touch through --control-h). */
.stepper { display: inline-flex; margin-left: auto; }
.stepper ~ .close { margin-left: 0; }
.step {
  min-width: var(--control-h);
  min-height: var(--control-h);
  padding: 0 var(--space-6);
  background: none;
  border: 0;
  color: var(--text-muted);
  line-height: 1;
  cursor: pointer;
}
.step:hover:not(:disabled) { color: var(--text); }
.step:disabled { opacity: 0.4; cursor: default; }
/* The 4px handle gets a 44px grab area on the phone sheet (v254 Tests). */
.grab { display: none; flex: none; }
@include phone {
  .grab { display: flex; justify-content: center; align-items: center; min-height: var(--hit-min); }
  .grab > .drag-handle { margin: 0; }
}
```

Re-run the measure: the compressed size must stay under 5120 bytes (the
warn line). If it would pass it, stop and report `BLOCKED: drawer stepper CSS
crosses the 5kB warn budget` — the budget is never raised.

- [ ] **Step 6: Run the specs to see them pass**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/layout.spec.ts --include src/app/ui/controls.spec.ts \
  --include src/app/ui/radius.spec.ts --include src/app/ui/elevation.spec.ts --include src/app/ui/hit-area.spec.ts
```
Expected: PASS, every pre-existing drawer case unchanged (widths, 85dvh,
80px drag, header slot, close icon, body scroll, V254-9's drag flag).

- [ ] **Step 7: Look at it**

With a local instance built from `.env` and the persistent profile signed in
(`node frontend/scripts/browse.mjs login --base <local>`; no credential on the
command line), open the gallery's demo drawer at three widths:

```bash
node frontend/scripts/browse.mjs shots --base <local> --out logs/v254/shots-11b --path /ui \
  --widths 390,768,1440 --click 'button:text-is("Open drawer")' --clip 'sb-drawer dialog'
```
No page passes a stepper yet (V254-12 and V254-16 wire it). Expected: the
sheet's handle sits where it did at 390, the header is unchanged at 768 and
1440, and every `.txt` starts with `page-scroll-x: 0`.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/app/ui/layout.ts frontend/src/app/ui/layout.drawer.component.scss \
  frontend/src/app/ui/layout.spec.ts frontend/src/app/ui/controls.spec.ts
git commit -m "feat(ui): drawer stepper with visible prev/next and arrow keys; 44px grab area on the sheet (V254-11b)"
```
Put the two budget figures (before, after) in the commit body.

### Task V254-12: `sb-split-host`: drawer or split by width, list floor, fold claim, vanished state

**Model:** sonnet — a new layout component; mode rule, fold claim and template shape are fixed by index Handoff 10, 11, 13.

**Files:**
- Create: `frontend/src/app/ui/split-host.ts`, `frontend/src/app/ui/split-host.spec.ts`
- Create: `frontend/src/app/ui/split-host.component.scss` (a one-line `:host` rule here; V254-13 writes the split layout with the divider)

**Interfaces:**
- Consumes: V254-11 `SelectionModel`, `SplitLayoutService`; V254-11b `Drawer.stepper`/`prev`/`next`; V254-2 `viewportStub`; `Button`, `Icon`.
- Produces:
  - `ui/split-host.ts`: `type SplitMode = 'drawer' | 'split'`; `LIST_MIN_PX = 720`; `SPLIT_DEFAULT = 60`; `listFits(hostWidth: number, listPct: number): boolean`; `splitMode(viewport: Viewport, hostWidth: number, listPct: number): SplitMode`; `interface SplitContext { $implicit: string }`; directives `SplitDetail` (`ng-template[sbSplitDetail]`) and `SplitHeader` (`ng-template[sbSplitHeader]`), each exposing `template: TemplateRef<SplitContext>`.
  - `SplitHost` (`sb-split-host`): inputs `selection = input.required<SelectionModel>()`, `heading = input('')`, `pageKey = input.required<string>()`, `drawerClass = input('')`; output `closed = output<void>()` (the user closed it; a page-made clear is not reported); `mode: Signal<SplitMode>`; projection `[split-list]`; host classes `split` (split mode) and `open` (a selection exists); pane `section.pane[role=region]` labelled by its `h2`; vanished copy `This item is no longer in the list` + `button.vanished-close`.
  - Also: `FOLDED_LIVE_PX = 56`, `LIVE_COLUMN_SELECTOR = 'aside.live-column'`, `liveFoldGain(doc: Document): number`.

Rules (index Handoff 10, 11, 13). `hostWidth` comes from a `ResizeObserver`
on the host. At `lg` a split detail folds the live column, so the host adds
`liveFoldGain` (column width minus 56), measured in the same callback: before
the fold (1016 + 264) and after it (1280 + 0) the total is the same, so the
mode never oscillates. **Never read `foldLive()` inside `mode`.** The host
claims the fold in split mode at `lg` with a selection and releases it on
close, mode change and destroy. Esc, focus return and the divider are
V254-13's.

- [ ] **Step 1: Write the failing host spec**

`frontend/src/app/ui/split-host.spec.ts`:

```ts
import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { installDialogPolyfill } from '../testing/dialog-polyfill';
import { Viewport, ViewportService } from './breakpoints';
import { provideMotion } from './motion/motion.service';
import { SelectionModel } from './selection';
import { SplitDetail, SplitHeader, SplitHost, listFits, liveFoldGain, splitMode } from './split-host';
import { SplitLayoutService } from './split-layout.service';
import { viewportStub } from './testing/viewport-stub';

@Component({
  imports: [SplitHost, SplitDetail, SplitHeader],
  template: `
    <sb-split-host [selection]="sel" heading="Detail" pageKey="test" [drawerClass]="drawerClass()" (closed)="onClosed()">
      <div split-list><button type="button" class="opener">list</button></div>
      <ng-template sbSplitDetail let-id><p class="detail">{{ id }}</p></ng-template>
      <ng-template sbSplitHeader let-id><span class="mark">{{ id }} mark</span></ng-template>
    </sb-split-host>
  `,
})
class Host {
  readonly ids = signal<readonly string[]>(['a', 'b', 'c']);
  readonly sel = new SelectionModel(this.ids);
  readonly drawerClass = signal('');
  closes = 0;
  onClosed(): void { this.closes += 1; }
}

const live = (width: number) => {
  document.querySelector('aside.live-column')?.remove();
  const aside = document.createElement('aside');
  aside.className = 'live-column';
  aside.getBoundingClientRect = () => ({ width }) as DOMRect;
  document.body.append(aside);
};

describe('sb-split-host (spec v254 §1.1, §1.2, §1.4)', () => {
  let fixture: ComponentFixture<Host>;
  let observed: ResizeObserverCallback | undefined;
  const el = () => fixture.nativeElement as HTMLElement;
  const q = <T extends Element>(selector: string) => el().querySelector<T>(selector);
  const layout = () => TestBed.inject(SplitLayoutService);
  function mount(viewport: Viewport): Host {
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), provideMotion(false), { provide: ViewportService, useValue: viewportStub(viewport) }],
    });
    fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
    return fixture.componentInstance;
  }
  function resize(width: number, liveWidth: number | null = null): void {
    if (liveWidth === null) document.querySelector('aside.live-column')?.remove();
    else live(liveWidth);
    observed!([{ contentRect: { width } } as ResizeObserverEntry], {} as ResizeObserver);
    fixture.detectChanges();
  }
  function open(id: string): void {
    fixture.componentInstance.sel.select(id);
    fixture.detectChanges();
  }

  beforeEach(() => {
    installDialogPolyfill();
    vi.stubGlobal('ResizeObserver', class {
      constructor(callback: ResizeObserverCallback) { observed = callback; }
      observe(): void {}
      disconnect(): void {}
    });
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    document.querySelector('aside.live-column')?.remove();
  });

  it('decides split by viewport and the 720px list floor', () => {
    expect(listFits(1200, 60)).toBe(true);
    expect(listFits(1199, 60)).toBe(false);
    expect((['xs', 'sm', 'md'] as const).map((v) => splitMode(v, 4000, 60))).toEqual(['drawer', 'drawer', 'drawer']);
    expect([splitMode('lg', 1200, 60), splitMode('lg', 1199, 60), splitMode('xl', 1500, 60)]).toEqual(['split', 'drawer', 'split']);
  });

  it('counts the width a folded live column frees', () => {
    expect(liveFoldGain(document)).toBe(0);
    live(320);
    expect(liveFoldGain(document)).toBe(264);
    live(40);
    expect(liveFoldGain(document)).toBe(-16);
  });

  it('opens the detail in a drawer below 1440, header template in the header slot', () => {
    mount('md').drawerClass.set('row-drawer');
    resize(1000);
    open('b');
    expect(q<HTMLDialogElement>('sb-drawer.row-drawer dialog')!.open).toBe(true);
    expect(q('sb-drawer .body .detail')!.textContent).toBe('b');
    expect(q('sb-drawer header .mark')!.textContent).toBe('b mark');
    expect(q('sb-drawer .step-next')).not.toBeNull();
    expect(q('section.pane')).toBeNull();
  });

  it('splits at 1440 as a non-modal region and folds the live column', () => {
    mount('lg');
    resize(1016, 320);
    open('b');
    const pane = q('section.pane')!;
    expect(pane.getAttribute('role')).toBe('region');
    expect(pane.getAttribute('aria-labelledby')).toBe(pane.querySelector('h2')!.id);
    expect(pane.querySelector('h2')!.textContent!.trim()).toBe('Detail');
    expect(pane.querySelector('.detail')!.textContent).toBe('b');
    expect(pane.querySelector('.mark')!.textContent).toBe('b mark');
    expect(q('sb-split-host dialog')).toBeNull();
    expect(q('sb-split-host [sbFocusTrap]')).toBeNull();
    expect(q('sb-split-host')!.classList).toContain('split');
    expect(layout().foldLive()).toBe(true);
  });

  it('falls back to the drawer when the list would go under 720px', () => {
    mount('lg');
    resize(1000);
    open('b');
    expect(q('section.pane')).toBeNull();
    expect(q<HTMLDialogElement>('sb-drawer dialog')!.open).toBe(true);
    expect(layout().foldLive()).toBe(false);
  });

  it('splits beside the live column at 1920 without folding it', () => {
    mount('xl');
    resize(1500, 320);
    open('a');
    expect(q('section.pane')).not.toBeNull();
    expect(layout().foldLive()).toBe(false);
  });

  it('hands a split detail over to the drawer on resize and releases the fold', () => {
    const host = mount('lg');
    resize(1280);
    open('b');
    expect(layout().foldLive()).toBe(true);
    resize(1000);
    expect(q('section.pane')).toBeNull();
    expect(q<HTMLDialogElement>('sb-drawer dialog')!.open).toBe(true);
    expect(host.sel.selected()).toBe('b');
    expect(layout().foldLive()).toBe(false);
    resize(1300);
    expect(q('section.pane .detail')!.textContent).toBe('b');
    expect(layout().foldLive()).toBe(true);
  });

  it('steps with ‹ › in the pane and ignores ←/→ there', () => {
    const host = mount('xl');
    resize(1500);
    open('a');
    expect(q<HTMLButtonElement>('.pane .step-prev')!.disabled).toBe(true);
    q<HTMLButtonElement>('.pane .step-next')!.click();
    fixture.detectChanges();
    expect(q('.pane .detail')!.textContent).toBe('b');
    q('.pane .detail')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }));
    fixture.detectChanges();
    expect(host.sel.selected()).toBe('b');
  });

  it('shows the vanished copy and closes from it', () => {
    const host = mount('xl');
    resize(1500);
    open('b');
    host.ids.set(['a', 'c']);
    fixture.detectChanges();
    expect(q('.pane .vanished')!.textContent).toContain('This item is no longer in the list');
    expect(q('.pane .detail')).toBeNull();
    q<HTMLButtonElement>('.pane button.vanished-close')!.click();
    fixture.detectChanges();
    expect(host.sel.selected()).toBeNull();
    expect(host.closes).toBe(1);
  });

  it('closes from the ✕ in both modes, once', () => {
    const host = mount('md');
    resize(1000);
    open('a');
    q<HTMLButtonElement>('sb-drawer .close')!.click();
    fixture.detectChanges();
    expect([host.sel.selected(), host.closes]).toEqual([null, 1]);
    TestBed.resetTestingModule();
    const split = mount('xl');
    resize(1500);
    open('a');
    q<HTMLButtonElement>('.pane .close')!.click();
    fixture.detectChanges();
    expect([split.sel.selected(), split.closes]).toEqual([null, 1]);
  });

  it('does not report a close the page made itself', () => {
    const host = mount('md');
    resize(1000);
    open('a');
    host.sel.clear();
    fixture.detectChanges();
    expect(host.closes).toBe(0);
  });

  it('releases the fold when destroyed with a detail open', () => {
    mount('lg');
    resize(1280);
    open('a');
    fixture.destroy();
    expect(layout().foldLive()).toBe(false);
  });
});
```

- [ ] **Step 2: Run it to see it fail**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/split-host.spec.ts
```
Expected: FAIL — `./split-host` missing.

- [ ] **Step 3: Implement `sb-split-host`**

`frontend/src/app/ui/split-host.ts`:

```ts
import { NgTemplateOutlet } from '@angular/common';
import {
  ChangeDetectionStrategy, Component, DestroyRef, Directive, ElementRef, TemplateRef,
  computed, contentChild, effect, inject, input, output, signal, untracked,
} from '@angular/core';

import { Viewport, ViewportService } from './breakpoints';
import { Button } from './button';
import { Icon } from './icon';
import { Drawer } from './layout';
import { SelectionModel } from './selection';
import { SplitLayoutService } from './split-layout.service';

export type SplitMode = 'drawer' | 'split';
/** The list never narrows below this in split view (spec v254 §1.2). */
export const LIST_MIN_PX = 720;
/** The list's share of the split, in percent (§1.2). */
export const SPLIT_DEFAULT = 60;
/** The live column's folded strip (V254-14). */
export const FOLDED_LIVE_PX = 56;
export const LIVE_COLUMN_SELECTOR = 'aside.live-column';

export function listFits(hostWidth: number, listPct: number): boolean {
  return (hostWidth * listPct) / 100 >= LIST_MIN_PX;
}

/** Split from 1440 when the list keeps its floor; the drawer otherwise (index Handoff 11). */
export function splitMode(viewport: Viewport, hostWidth: number, listPct: number): SplitMode {
  return (viewport === 'lg' || viewport === 'xl') && listFits(hostWidth, listPct) ? 'split' : 'drawer';
}

/** Width the host gains when the live column folds to its strip; measured
 *  alongside the host, so it reads 0 once the fold has happened. */
export function liveFoldGain(doc: Document): number {
  const column = doc.querySelector(LIVE_COLUMN_SELECTOR);
  return column ? column.getBoundingClientRect().width - FOLDED_LIVE_PX : 0;
}

export interface SplitContext { $implicit: string }

/** `<ng-template sbSplitDetail let-id>`: the detail body for the selected id. */
@Directive({ selector: 'ng-template[sbSplitDetail]' })
export class SplitDetail {
  readonly template = inject<TemplateRef<SplitContext>>(TemplateRef);
  static ngTemplateContextGuard(_dir: SplitDetail, ctx: unknown): ctx is SplitContext { return true; }
}

/** `<ng-template sbSplitHeader let-id>`: extra header content beside the heading. */
@Directive({ selector: 'ng-template[sbSplitHeader]' })
export class SplitHeader {
  readonly template = inject<TemplateRef<SplitContext>>(TemplateRef);
  static ngTemplateContextGuard(_dir: SplitHeader, ctx: unknown): ctx is SplitContext { return true; }
}

let nextHeadingId = 0;

/** A list and its detail (spec v254 §1.1): `sb-drawer` below 1440 or under
 *  the 720px floor, a non-modal pane beside the list above. The detail comes
 *  as templates: `ng-content` cannot be re-projected (index Handoff 10). */
@Component({
  selector: 'sb-split-host',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Button, Drawer, Icon, NgTemplateOutlet],
  styleUrl: './split-host.component.scss',
  host: {
    '[class.split]': "mode() === 'split'",
    '[class.open]': 'selection().selected() !== null',
    '[style.--split-list]': 'listPct()',
  },
  template: `
    <div class="list"><ng-content select="[split-list]" /></div>
    @if (mode() === 'split') {
      @if (selection().selected(); as id) {
        <section class="pane" role="region" [attr.aria-labelledby]="headingId">
          <header>
            <h2 [id]="headingId">{{ heading() }}</h2>
            @if (header(); as h) {
              <span class="pane-header"><ng-container [ngTemplateOutlet]="h.template" [ngTemplateOutletContext]="{ $implicit: id }" /></span>
            }
            <span class="stepper">
              <button type="button" class="step step-prev" aria-label="Previous" [disabled]="!selection().hasPrev()" (click)="selection().prev()"><sb-icon name="collapse" title="" /></button>
              <button type="button" class="step step-next" aria-label="Next" [disabled]="!selection().hasNext()" (click)="selection().next()"><sb-icon name="expand" title="" /></button>
            </span>
            <button type="button" class="close" aria-label="Close" (click)="close()"><sb-icon name="close" title="" /></button>
          </header>
          <div class="pane-body"><ng-container [ngTemplateOutlet]="body" [ngTemplateOutletContext]="{ $implicit: id }" /></div>
        </section>
      }
    } @else {
      <sb-drawer [class]="drawerClass()" [open]="selection().selected() !== null" [heading]="heading()"
                 [stepper]="selection().stepper()" (prev)="selection().prev()" (next)="selection().next()" (closed)="onDrawerClosed()">
        @if (headerTemplate() && selection().selected(); as id) {
          <span drawer-header class="split-drawer-header"><ng-container [ngTemplateOutlet]="headerTemplate()" [ngTemplateOutletContext]="{ $implicit: id }" /></span>
        }
        @if (selection().selected(); as id) {
          <ng-container [ngTemplateOutlet]="body" [ngTemplateOutletContext]="{ $implicit: id }" />
        }
      </sb-drawer>
    }
    <ng-template #body let-id>
      @if (selection().vanished()) {
        <div class="vanished">
          <p>This item is no longer in the list</p>
          <button sb-button variant="ghost" type="button" class="vanished-close" (click)="close()">Close</button>
        </div>
      } @else {
        <ng-container [ngTemplateOutlet]="detail().template" [ngTemplateOutletContext]="{ $implicit: id }" />
      }
    </ng-template>
  `,
})
export class SplitHost {
  readonly selection = input.required<SelectionModel>();
  readonly heading = input('');
  /** Names this page's remembered divider position (V254-13). */
  readonly pageKey = input.required<string>();
  readonly drawerClass = input('');
  readonly closed = output<void>();

  protected readonly detail = contentChild.required(SplitDetail);
  protected readonly header = contentChild(SplitHeader);
  protected readonly headerTemplate = computed(() => this.header()?.template ?? null);
  protected readonly headingId = `sb-split-heading-${nextHeadingId++}`;
  /** The list's share in split view; V254-13 makes it adjustable. */
  protected readonly listPct = signal(SPLIT_DEFAULT);

  private readonly viewport = inject(ViewportService);
  private readonly layout = inject(SplitLayoutService);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly destroyRef = inject(DestroyRef);
  private readonly width = signal(typeof window === 'undefined' ? 0 : window.innerWidth);
  private readonly gain = signal(0);

  readonly mode = computed<SplitMode>(() => {
    const viewport = this.viewport.viewport();
    const width = this.width() + (viewport === 'lg' ? this.gain() : 0);
    return splitMode(viewport, width, this.listPct());
  });

  constructor() {
    this.observeWidth();
    effect(() => {
      const fold = this.mode() === 'split' && this.viewport.viewport() === 'lg' && this.selection().selected() !== null;
      untracked(() => (fold ? this.layout.claim(this) : this.layout.release(this)));
    });
    this.destroyRef.onDestroy(() => this.layout.release(this));
  }

  /** ✕, the vanished Close, or the drawer's own close: one path. */
  protected close(): void {
    this.selection().clear();
    this.layout.release(this);
    this.closed.emit();
  }

  /** The drawer closed itself (✕, Escape, backdrop, swipe); a page-made clear is not reported. */
  protected onDrawerClosed(): void {
    if (this.selection().selected() !== null) this.close();
  }

  private observeWidth(): void {
    if (typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver((entries) => {
      this.width.set(entries[0]?.contentRect.width ?? this.width());
      this.gain.set(liveFoldGain(document));
    });
    observer.observe(this.host.nativeElement);
    this.destroyRef.onDestroy(() => observer.disconnect());
  }
}
```

`frontend/src/app/ui/split-host.component.scss` (V254-13 adds the split
layout and pane styles beside the divider):

```scss
@use 'sb' as *;

:host { display: block; min-width: 0; }
```

- [ ] **Step 4: Run the specs to see them pass, and the style gates**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/split-host.spec.ts \
  --include src/app/ui/style-rules.spec.ts --include src/app/ui/scss-foundation.spec.ts --include src/app/ui/hit-area.spec.ts
```
Expected: PASS (the style gates walk every `.scss`). If v252 named a gate
spec differently, `git grep -ln "rawMediaPx" frontend/src` and include it.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/split-host.ts frontend/src/app/ui/split-host.component.scss frontend/src/app/ui/split-host.spec.ts
git commit -m "feat(ui): sb-split-host -- drawer below 1440, split view above, 720px list floor, vanished state (V254-12)"
```
No page uses it until V254-15; V254-16 checks it at all six widths.

