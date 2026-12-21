# v277 — Trading desk, release 2, part 2: the popover directive and the `sb-select` listbox

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§2.2 Selects and dates, Risks, Testing and acceptance; "Brief-time corrections, release 2" item 3 wins over §2)
**Index:** [2026-12-16-v277-trading-desk-2-controls_0-index.md](2026-12-16-v277-trading-desk-2-controls_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff bind every task below.

Tasks V277-22..V277-25. Release 1 is merged on `main` before any of these start, and part 1's V277-21 has
added `LISTBOX_SELECT_QUERY`, `ViewportService.listboxSelect: Signal<boolean>` (false without `matchMedia`)
and `viewportStub(viewport, { finePointer?, listboxSelect? })` (`listboxSelect` default false). Line numbers
below are of `main` before release 2; where an earlier task shifts a line, find the quoted text instead.

Test environment facts these tasks rely on (`src/test-setup.ts`): the Popover API is polyfilled for every spec
(`app/testing/popover-polyfill.ts`): it is strict — `showPopover()` on an element without a `popover`
attribute throws `NotSupportedError`, a second show throws `InvalidStateError` — and the open state is the
attribute `data-popover-open` (`POPOVER_OPEN_ATTR`), because jsdom cannot match `:popover-open`. jsdom has no
layout: `offsetWidth`, `clientWidth` and `getBoundingClientRect()` are 0 unless a spec defines them.

Frontend narrow run, from the worktree root (never `cd frontend`):
`node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include <spec path relative to frontend/>`.

# Phase 3: The shared popover

### Task V277-22: Shared popover directive (its panel carries `.elev-overlay`)

**Model:** sonnet — a new directive with event wiring and top-layer guards, modelled on `sb-hint`'s popover code.

**Files:**
- Create: `frontend/src/app/ui/popover-panel.ts`
- Create: `frontend/src/app/ui/popover-panel.spec.ts`
- Read only: `frontend/src/app/ui/hint.ts` (`supportsPopover()` :34, `clampPopover` :54-71, the open effect :297-315, `show`/`hide` guards :409-423) — the pattern this copies; `frontend/src/app/ui/hint.spec.ts` :267-305 (the "without the Popover API" fallback describe, whose prototype-deleting setup the new spec repeats).
- No `popover-panel.component.scss`: a directive has no stylesheet, the position rules are host style bindings, and the surface comes from the global `.elev-overlay` (`frontend/src/styles.scss:190`: `--surface-overlay`, `--border-strong`, `--panel-radius`, overlay shadow). Padding, width and font belong to each owner's stylesheet.

**Interfaces:**
- Consumes: `supportsPopover(): boolean` from `./hint` (exists).
- Produces (V277-23, V277-26, V277-28 and V277-51 rely on these names):
  - `export type PopoverDismiss = 'route' | 'outside' | 'escape';`
  - `export function placeBelow(anchor: { left: number; top: number; bottom: number; width: number }, panel: { width: number; height: number }, viewport: { width: number; height: number }, gap = 4): { top: number; left: number }` — left edges aligned, `gap` px under the anchor; flipped above when it would cross the bottom 8px margin and it fits above (or there is more room above than below); clamped 8px inside every edge, top and left margins winning for a panel larger than the viewport.
  - `@Directive({ selector: '[sbPopoverPanel]' }) export class PopoverPanel { readonly anchor = input.required<HTMLElement>({ alias: 'sbPopoverPanel' }); readonly open = input(false); readonly dismissed = output<PopoverDismiss>(); }` — the host element gets `popover="manual"` (when the engine has the API) and the class `elev-overlay`; open shows it in the top layer (fallback: `position: fixed`, `display: none` while closed), placed by `placeBelow` from the anchor's viewport rect with `min-width` = the anchor's width, repositioned on open, on `resize` and on any `scroll` (capture). While open it emits `'route'` on a router `NavigationStart`, `'outside'` on a `pointerdown` outside both the panel and the anchor, `'escape'` on an Escape `keydown` inside the panel (default prevented, propagation stopped). **It never closes itself:** the owner sets `open` false, and returns focus to its trigger on `'escape'` (index Handoff item 7).

Why a directive and not a component: the listbox is a `<ul role="listbox">`, the date panel and More filters are
`<div>`s, and each owner styles its own content; the directive adds only placement, the top layer and the three
dismissal signals. Top layer means "above drawers and split views" (§2.2) without a z-index race: a popover shown
after a modal `<dialog>` opened sits above it.

- [ ] **Step 1: Write the failing test**

Create `frontend/src/app/ui/popover-panel.spec.ts`:

```ts
import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { NavigationEnd, NavigationStart, Router } from '@angular/router';
import { Subject } from 'rxjs';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { POPOVER_OPEN_ATTR } from '../testing/popover-polyfill';
import { PopoverDismiss, PopoverPanel, placeBelow } from './popover-panel';

const VIEWPORT = { width: 1440, height: 900 };
const PANEL = { width: 200, height: 300 };
const anchorAt = (left: number, top: number, width = 160, height = 32) => ({ left, top, bottom: top + height, width });

describe('placeBelow (v277 §2.2)', () => {
  it('opens 4px under the anchor with the left edges aligned', () => {
    expect(placeBelow(anchorAt(100, 100), PANEL, VIEWPORT)).toEqual({ top: 136, left: 100 });
  });

  it('takes the gap it is given', () => {
    expect(placeBelow(anchorAt(100, 100), PANEL, VIEWPORT, 0)).toEqual({ top: 132, left: 100 });
  });

  it('flips above when it would cross the bottom margin and fits above', () => {
    expect(placeBelow(anchorAt(100, 700), PANEL, VIEWPORT)).toEqual({ top: 396, left: 100 });
  });

  it('stays below, clamped, when neither side fits and there is more room below', () => {
    expect(placeBelow(anchorAt(100, 200), { width: 200, height: 800 }, VIEWPORT).top).toBe(900 - 8 - 800);
  });

  it('stays 8px inside the left and right edges', () => {
    expect(placeBelow(anchorAt(1400, 100), PANEL, VIEWPORT).left).toBe(1440 - 8 - 200);
    expect(placeBelow(anchorAt(2, 100), PANEL, VIEWPORT).left).toBe(8);
  });

  it('pins a panel taller than the viewport to the top margin', () => {
    expect(placeBelow(anchorAt(100, 400), { width: 200, height: 1000 }, VIEWPORT).top).toBe(8);
  });
});

@Component({
  imports: [PopoverPanel],
  template: `
    <button #trigger type="button" class="trigger">Open</button>
    <div class="panel" [sbPopoverPanel]="trigger" [open]="open()" (dismissed)="note($event)">
      <button type="button" class="inside">Inside</button>
    </div>
    <p class="elsewhere">Elsewhere</p>
  `,
})
class Host {
  readonly open = signal(false);
  readonly reasons: PopoverDismiss[] = [];
  note(reason: PopoverDismiss): void {
    this.reasons.push(reason);
  }
}

describe('PopoverPanel (v277 §2.2)', () => {
  let fixture: ComponentFixture<Host>;
  let events: Subject<unknown>;
  const el = () => fixture.nativeElement as HTMLElement;
  const panel = () => el().querySelector('.panel') as HTMLElement;
  const trigger = () => el().querySelector('.trigger') as HTMLButtonElement;
  const setOpen = (open: boolean) => {
    fixture.componentInstance.open.set(open);
    fixture.detectChanges();
  };
  const fire = (target: EventTarget, event: Event) => {
    target.dispatchEvent(event);
    fixture.detectChanges();
  };

  beforeEach(() => {
    events = new Subject<unknown>();
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), { provide: Router, useValue: { events } }],
    });
    fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
  });

  afterEach(() => {
    const root = document.documentElement as unknown as Record<string, unknown>;
    delete root['clientWidth'];
    delete root['clientHeight'];
  });

  it('is a manual popover on the overlay surface, closed at rest', () => {
    expect(panel().getAttribute('popover')).toBe('manual');
    expect(panel().classList).toContain('elev-overlay');
    expect(panel().hasAttribute(POPOVER_OPEN_ATTR)).toBe(false);
  });

  it('shows the panel while open is true and hides it when it turns false', () => {
    setOpen(true);
    expect(panel().hasAttribute(POPOVER_OPEN_ATTR)).toBe(true);
    setOpen(false);
    expect(panel().hasAttribute(POPOVER_OPEN_ATTR)).toBe(false);
  });

  it('places the panel from the anchor rect on open, and again on resize and on scroll', () => {
    const rect = { left: 100, top: 100, bottom: 132, right: 260, width: 160, height: 32 };
    trigger().getBoundingClientRect = () => ({ ...rect, x: rect.left, y: rect.top, toJSON: () => rect }) as DOMRect;
    Object.defineProperty(panel(), 'offsetWidth', { configurable: true, value: 200 });
    Object.defineProperty(panel(), 'offsetHeight', { configurable: true, value: 300 });
    Object.defineProperty(document.documentElement, 'clientWidth', { configurable: true, value: 1440 });
    Object.defineProperty(document.documentElement, 'clientHeight', { configurable: true, value: 900 });

    setOpen(true);
    expect([panel().style.position, panel().style.top, panel().style.left, panel().style.minWidth])
      .toEqual(['fixed', '136px', '100px', '160px']);

    Object.assign(rect, { top: 700, bottom: 732 });
    fire(window, new Event('resize'));
    expect(panel().style.top).toBe('396px');

    Object.assign(rect, { left: 300, right: 460 });
    fire(document.body, new Event('scroll'));
    expect(panel().style.left).toBe('300px');
  });

  it('emits route on a NavigationStart while open, and nothing while closed', () => {
    events.next(new NavigationStart(1, '/elsewhere'));
    expect(fixture.componentInstance.reasons).toEqual([]);
    setOpen(true);
    events.next(new NavigationEnd(1, '/here', '/here'));
    events.next(new NavigationStart(2, '/elsewhere'));
    expect(fixture.componentInstance.reasons).toEqual(['route']);
  });

  it('emits outside on a pointer-down outside both the panel and its anchor', () => {
    setOpen(true);
    fire(trigger(), new Event('pointerdown', { bubbles: true }));
    fire(el().querySelector('.inside')!, new Event('pointerdown', { bubbles: true }));
    expect(fixture.componentInstance.reasons).toEqual([]);
    fire(el().querySelector('.elsewhere')!, new Event('pointerdown', { bubbles: true }));
    expect(fixture.componentInstance.reasons).toEqual(['outside']);
    setOpen(false);
    fire(el().querySelector('.elsewhere')!, new Event('pointerdown', { bubbles: true }));
    expect(fixture.componentInstance.reasons).toEqual(['outside']);
  });

  it('emits escape on Escape inside the panel and keeps the key from reaching a drawer', () => {
    setOpen(true);
    const other = new KeyboardEvent('keydown', { key: 'a', bubbles: true, cancelable: true });
    fire(el().querySelector('.inside')!, other);
    expect(fixture.componentInstance.reasons).toEqual([]);
    const escape = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true });
    fire(el().querySelector('.inside')!, escape);
    expect(fixture.componentInstance.reasons).toEqual(['escape']);
    expect(escape.defaultPrevented).toBe(true);
  });

  it('never closes itself: the owner decides', () => {
    setOpen(true);
    fire(el().querySelector('.elsewhere')!, new Event('pointerdown', { bubbles: true }));
    expect(panel().hasAttribute(POPOVER_OPEN_ATTR)).toBe(true);
  });

  it('is destroyed while open without throwing', () => {
    setOpen(true);
    expect(() => fixture.destroy()).not.toThrow();
  });
});

describe('PopoverPanel without the Popover API (fallback)', () => {
  const NAMES = ['showPopover', 'hidePopover', 'togglePopover'] as const;
  const proto = HTMLElement.prototype as unknown as Record<string, unknown>;
  const saved: Record<string, unknown> = {};
  let fixture: ComponentFixture<Host>;

  beforeEach(() => {
    for (const name of NAMES) {
      saved[name] = proto[name];
      delete proto[name];
    }
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), { provide: Router, useValue: { events: new Subject() } }],
    });
    fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
  });

  afterEach(() => {
    for (const name of NAMES) proto[name] = saved[name];
  });

  it('keeps a fixed box with no popover attribute, hidden until open', () => {
    const panel = (fixture.nativeElement as HTMLElement).querySelector('.panel') as HTMLElement;
    expect(panel.hasAttribute('popover')).toBe(false);
    expect([panel.style.position, panel.style.display]).toEqual(['fixed', 'none']);
    fixture.componentInstance.open.set(true);
    fixture.detectChanges();
    expect(panel.style.display).toBe('');
  });
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/popover-panel.spec.ts`
Expected: FAIL — `Cannot find module './popover-panel'` (or its exports are undefined).

- [ ] **Step 3: Write the directive**

Create `frontend/src/app/ui/popover-panel.ts`:

```ts
import { Directive, ElementRef, effect, inject, input, output, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { NavigationStart, Router } from '@angular/router';
import { filter } from 'rxjs';

import { supportsPopover } from './hint';

/** Why an open panel asks to close (spec v277 §2.2). The owner closes it. */
export type PopoverDismiss = 'route' | 'outside' | 'escape';

/** Space kept between a panel and every viewport edge. */
const MARGIN = 8;

const clamp = (value: number, min: number, max: number): number => Math.max(min, Math.min(value, max));

/**
 * Where an open panel goes (spec v277 §2.2, "popovers stay inside the
 * viewport"): `gap` px under its anchor with the left edges aligned, flipped
 * above when it would cross the bottom margin and it fits above (or there is
 * more room above than below), and clamped MARGIN px inside every edge -- the
 * top and left margins winning for a panel larger than the viewport. Pure:
 * jsdom has no layout, so this is the geometry a unit test can prove.
 */
export function placeBelow(
  anchor: { left: number; top: number; bottom: number; width: number },
  panel: { width: number; height: number },
  viewport: { width: number; height: number },
  gap = 4,
): { top: number; left: number } {
  const below = anchor.bottom + gap;
  const above = anchor.top - gap - panel.height;
  const fitsBelow = below + panel.height <= viewport.height - MARGIN;
  const fitsAbove = above >= MARGIN;
  const flip = !fitsBelow && (fitsAbove || anchor.top > viewport.height - anchor.bottom);
  return {
    top: clamp(flip ? above : below, MARGIN, viewport.height - MARGIN - panel.height),
    left: clamp(anchor.left, MARGIN, viewport.width - MARGIN - panel.width),
  };
}

/**
 * One popover for the listbox, the date panel and More filters (spec v277
 * §2.2, §2.3). The host element becomes a `popover="manual"` box in the top
 * layer -- above drawers and split views, outside every ancestor's clip --
 * on the overlay surface (`.elev-overlay`, which also gives danger-quiet its
 * overlay rule, release-2 part 1). Without the Popover API it is a
 * `position: fixed` box hidden while closed, as sb-hint's fallback is.
 *
 * It only places and reports: `dismissed` says why it should close (route
 * change, a pointer-down outside it and its anchor, Escape inside it) and
 * the owner sets `open` false, returning focus to its trigger on 'escape'.
 */
@Directive({
  selector: '[sbPopoverPanel]',
  host: {
    class: 'elev-overlay',
    '[style.position]': '"fixed"',
    '[style.inset]': '"auto"',
    '[style.margin]': '"0"',
    '[style.z-index]': '20',
    '[style.top.px]': 'top()',
    '[style.left.px]': 'left()',
    '[style.min-width.px]': 'minWidth()',
    '[style.display]': 'native || open() ? null : "none"',
    '(keydown)': 'onKeydown($event)',
  },
})
export class PopoverPanel {
  readonly anchor = input.required<HTMLElement>({ alias: 'sbPopoverPanel' });
  readonly open = input(false);
  readonly dismissed = output<PopoverDismiss>();

  /** Read once: an engine does not gain or lose the Popover API mid-session. */
  protected readonly native = supportsPopover();
  protected readonly top = signal(0);
  protected readonly left = signal(0);
  protected readonly minWidth = signal<number | null>(null);

  private readonly host = inject(ElementRef<HTMLElement>).nativeElement as HTMLElement;
  /** Shown by this instance and not hidden yet (the polyfill cannot match :popover-open). */
  private shown = false;

  private readonly reposition = (): void => {
    const rect = this.anchor().getBoundingClientRect();
    const root = document.documentElement;
    const place = placeBelow(
      rect,
      { width: this.host.offsetWidth, height: this.host.offsetHeight },
      { width: root.clientWidth, height: root.clientHeight },
    );
    this.top.set(place.top);
    this.left.set(place.left);
    this.minWidth.set(rect.width || null);
  };

  private readonly onPointerDown = (event: Event): void => {
    const target = event.target as Node | null;
    if (target && (this.host.contains(target) || this.anchor().contains(target))) return;
    this.dismissed.emit('outside');
  };

  constructor() {
    // Set before the first show: the attribute must exist when showPopover() runs.
    if (this.native) this.host.setAttribute('popover', 'manual');

    inject(Router, { optional: true })?.events
      .pipe(filter((event) => event instanceof NavigationStart), takeUntilDestroyed())
      .subscribe(() => {
        if (this.open()) this.dismissed.emit('route');
      });

    /** Open -> show, place, follow resize and every scroll (a panel body
     *  scrolls without moving the window), listen for outside presses.
     *  Closed or destroyed -> the cleanup undoes all of it. */
    effect((onCleanup) => {
      if (!this.open()) return;
      this.show();
      this.reposition();
      const frame = requestAnimationFrame(this.reposition);
      document.addEventListener('pointerdown', this.onPointerDown, true);
      window.addEventListener('scroll', this.reposition, { capture: true, passive: true });
      window.addEventListener('resize', this.reposition, { passive: true });
      onCleanup(() => {
        cancelAnimationFrame(frame);
        document.removeEventListener('pointerdown', this.onPointerDown, true);
        window.removeEventListener('scroll', this.reposition, true);
        window.removeEventListener('resize', this.reposition);
        this.hide();
      });
    });
  }

  protected onKeydown(event: KeyboardEvent): void {
    if (event.key !== 'Escape' || !this.open()) return;
    // A drawer around the owner must not close on the same key.
    event.preventDefault();
    event.stopPropagation();
    this.dismissed.emit('escape');
  }

  /** Guarded as sb-hint's are: showPopover() throws on a disconnected or already-open popover. */
  private show(): void {
    if (!this.native || this.shown || !this.host.isConnected) return;
    this.host.showPopover();
    this.shown = true;
  }

  private hide(): void {
    if (!this.shown) return;
    this.shown = false;
    if (this.host.isConnected) this.host.hidePopover();
  }
}
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/popover-panel.spec.ts --include src/app/ui/hint.spec.ts`
Expected: PASS, 0 failed (`hint.spec.ts` proves `supportsPopover` and the polyfill are untouched).

If the resize/scroll test reads stale `top`/`left`, the effect ran before the host bindings: keep the
`detectChanges()` inside `fire` — a signal set from an event handler reaches the host style only on the next
change detection in a zoneless TestBed.

- [ ] **Step 5: Commit**

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

```bash
git add frontend/src/app/ui/popover-panel.ts frontend/src/app/ui/popover-panel.spec.ts
git commit -m "feat(ui): sbPopoverPanel, one top-layer popover for listbox, dates and filters (v277 V277-22)"
```


# Phase 4: The `sb-select` listbox

### Task V277-23: `sb-select` listbox mode: render, pointer, ARIA

**Model:** sonnet — a second template branch on an existing component with ARIA wiring and a mode effect; one file family.

**Files:**
- Modify: `frontend/src/app/ui/form-controls.ts` (imports :1-5; the `Select` component :41-82 — template and class)
- Test: `frontend/src/app/ui/form-controls.spec.ts` (imports :1-9; append a new describe at the end)
- Read only: `frontend/src/app/ui/field.ts` (`SB_FIELD`, `FieldContext.label()`), `frontend/src/app/ui/breakpoints.ts` (`listboxSelect`, V277-21), `frontend/src/app/ui/testing/viewport-stub.ts` (V277-21).
- Styling of the trigger and the list is V277-23b (split from this task at the 20 KB cap); between the two commits the listbox works but is unstyled.

**Interfaces:**
- Consumes: `ViewportService.listboxSelect: Signal<boolean>` and `viewportStub(viewport, { finePointer?, listboxSelect? })` (V277-21); `PopoverPanel` (`[sbPopoverPanel]`, `open`, `(dismissed)`), `PopoverDismiss` (V277-22); `POPOVER_OPEN_ATTR` from `frontend/src/app/testing/popover-polyfill.ts` (exists).
- Produces: `Select` keeps every input and output (`value` model, `options`, `label`, `ariaLabel`, `placeholder`, `disabled`), the `in-field` host class and `controlName` naming. Native branch unchanged. Listbox branch: `label.field > button.select-trigger[type=button][role=combobox][aria-haspopup=listbox][aria-expanded][aria-controls][aria-activedescendant while open]` holding `span.select-value`, then — outside the `<label>` — `ul.select-list[role=listbox][id][sbPopoverPanel]` with one `li.select-option[role=option][id][aria-selected]` per choice (the placeholder first, value `''`, when one is set; `.active` on the active one). Protected members V277-24 builds on: `open: WritableSignal<boolean>`, `active: WritableSignal<number>` (-1 while closed), `optionId(i: number): string`, `choices: Signal<SelectOption[]>`, `selectedIndex: Signal<number>`, `listbox: Signal<boolean>`, `openList(at: 'selected' | 'first' | 'last' = 'selected'): void`, `choose(i: number): void` (sets the value, closes, focuses the trigger), `close(refocus: boolean): void`. The test host `ListHost`, `LIST_OPTIONS` and the describe `'sb-select listbox mode (v277 §2.2)'` with its `mount(listboxSelect)`, `trigger(id?)`, `list(id?)`, `options(id?)`, `fire`, `click` helpers are what V277-23b and V277-24 append to.

Correction 3: `sb-select` renders a button and listbox on a fine pointer at 1024px and wider (`listboxSelect()`),
the native `<select>` otherwise; callers' templates do not change. Focus stays on the trigger the whole time
(the WAI-ARIA select-only combobox: `aria-activedescendant` names the active option), so an option's
`pointerdown` is cancelled. The list sits outside the `<label>`: a click on an option inside a label would also
activate the trigger and reopen the list. Keyboard is V277-24.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/ui/form-controls.spec.ts`:

1. The imports become:

```ts
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Component, WritableSignal, provideZonelessChangeDetection, signal } from '@angular/core';
import { beforeEach, describe, expect, it } from 'vitest';

import { POPOVER_OPEN_ATTR } from '../testing/popover-polyfill';
import { ViewportService } from './breakpoints';
import { Checkbox, Select, TextArea, TextInput } from './form-controls';
import { Field } from './field';
import { componentCss, ruleBody } from './testing/component-css';
import { viewportStub } from './testing/viewport-stub';
```

2. Append at the end of the file:

```ts
/* -- v277 §2.2: the listbox mode -------------------------------------------- */

const LIST_OPTIONS = [
  { value: 'rsi', label: 'RSI' },
  { value: 'macd', label: 'MACD' },
  { value: 'bb', label: 'Bollinger bands' },
  { value: 'mfi', label: 'MFI' },
];

@Component({
  imports: [Field, Select],
  template: `
    <sb-select id="strategy" label="Strategy" placeholder="Any strategy"
      [options]="options" [(value)]="value" [disabled]="off()" />
    <sb-field id="f-horizon" label="Horizon" size="s">
      <sb-select id="horizon" [options]="options" />
    </sb-field>
    <p class="elsewhere">Elsewhere</p>
  `,
})
class ListHost {
  readonly options = LIST_OPTIONS;
  readonly value = signal('');
  readonly off = signal(false);
}

describe('sb-select listbox mode (v277 §2.2)', () => {
  let fixture: ComponentFixture<ListHost>;
  let stub: Partial<ViewportService>;
  const el = () => fixture.nativeElement as HTMLElement;
  const trigger = (id = 'strategy') => el().querySelector(`#${id} button.select-trigger`) as HTMLButtonElement;
  const list = (id = 'strategy') => el().querySelector(`#${id} ul.select-list`) as HTMLElement;
  const options = (id = 'strategy') => [...list(id).querySelectorAll<HTMLElement>('li.select-option')];
  const fire = (target: EventTarget, event: Event) => {
    target.dispatchEvent(event);
    fixture.detectChanges();
  };
  const click = () => new MouseEvent('click', { bubbles: true });

  function mount(listboxSelect: boolean): void {
    stub = viewportStub('md', { finePointer: listboxSelect, listboxSelect });
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), { provide: ViewportService, useValue: stub }],
    });
    fixture = TestBed.createComponent(ListHost);
    fixture.detectChanges();
  }

  it('keeps the native select, unchanged, when the mode is native', () => {
    mount(false);
    expect(el().querySelector('#strategy .select-trigger')).toBeNull();
    expect([...el().querySelectorAll('#strategy select option')].map((o) => o.textContent!.trim()))
      .toEqual(['Any strategy', 'RSI', 'MACD', 'Bollinger bands', 'MFI']);
  });

  it('draws a combobox trigger and a listbox in place of the select', () => {
    mount(true);
    expect(el().querySelector('#strategy select')).toBeNull();
    const t = trigger();
    expect([t.type, t.getAttribute('role'), t.getAttribute('aria-haspopup'), t.getAttribute('aria-expanded')])
      .toEqual(['button', 'combobox', 'listbox', 'false']);
    expect(t.getAttribute('aria-controls')).toBe(list().id);
    expect(t.hasAttribute('aria-activedescendant')).toBe(false);
    expect([list().getAttribute('role'), list().getAttribute('popover')]).toEqual(['listbox', 'manual']);
    expect(list().classList).toContain('elev-overlay');
    expect(list().closest('label')).toBeNull();
    expect(options().map((o) => [o.getAttribute('role'), o.textContent!.trim()])).toEqual([
      ['option', 'Any strategy'], ['option', 'RSI'], ['option', 'MACD'], ['option', 'Bollinger bands'], ['option', 'MFI'],
    ]);
    expect(new Set(options().map((o) => o.id)).size).toBe(5);
    expect(t.textContent!.trim()).toBe('Any strategy');
  });

  it('keeps the visible label and the names sb-field gives, on the trigger and the list', () => {
    mount(true);
    expect(el().querySelector('#strategy label .sb-label')!.textContent!.trim()).toBe('Strategy');
    // The <label> names the trigger, as it names the native select.
    expect(trigger().hasAttribute('aria-label')).toBe(false);
    expect(list().getAttribute('aria-label')).toBe('Strategy');
    expect(trigger('horizon').getAttribute('aria-label')).toBe('Horizon');
    expect(list('horizon').getAttribute('aria-label')).toBe('Horizon');
    expect(el().querySelector('#horizon')!.classList).toContain('in-field');
  });

  it('opens on a click with the selected option active and marked selected', () => {
    mount(true);
    fixture.componentInstance.value.set('macd');
    fixture.detectChanges();
    expect(trigger().textContent!.trim()).toBe('MACD');
    fire(trigger(), click());
    expect(trigger().getAttribute('aria-expanded')).toBe('true');
    expect(list().hasAttribute(POPOVER_OPEN_ATTR)).toBe(true);
    expect(trigger().getAttribute('aria-activedescendant')).toBe(options()[2].id);
    expect(options().map((o) => o.getAttribute('aria-selected'))).toEqual(['false', 'false', 'true', 'false', 'false']);
    expect(options()[2].classList).toContain('active');
  });

  it('chooses an option on click, closes, and gives focus back to the trigger', () => {
    mount(true);
    fire(trigger(), click());
    fire(options()[4], click());
    expect(fixture.componentInstance.value()).toBe('mfi');
    expect(trigger().getAttribute('aria-expanded')).toBe('false');
    expect(trigger().hasAttribute('aria-activedescendant')).toBe(false);
    expect(list().hasAttribute(POPOVER_OPEN_ATTR)).toBe(false);
    expect(document.activeElement).toBe(trigger());
    expect(trigger().textContent!.trim()).toBe('MFI');
  });

  it('keeps focus on the trigger while an option is pressed, and follows the pointer', () => {
    mount(true);
    fire(trigger(), click());
    const press = new Event('pointerdown', { bubbles: true, cancelable: true });
    fire(options()[1], press);
    expect(press.defaultPrevented).toBe(true);
    fire(options()[3], new Event('pointermove', { bubbles: true }));
    expect(trigger().getAttribute('aria-activedescendant')).toBe(options()[3].id);
  });

  it('closes on a second click of the trigger, or a press outside, without choosing', () => {
    mount(true);
    fire(trigger(), click());
    fire(trigger(), click());
    expect(trigger().getAttribute('aria-expanded')).toBe('false');
    fire(trigger(), click());
    fire(el().querySelector('.elsewhere')!, new Event('pointerdown', { bubbles: true }));
    expect(trigger().getAttribute('aria-expanded')).toBe('false');
    expect(fixture.componentInstance.value()).toBe('');
  });

  it('disables the trigger and closes an open list when disabled', () => {
    mount(true);
    fire(trigger(), click());
    fixture.componentInstance.off.set(true);
    fixture.detectChanges();
    expect(trigger().disabled).toBe(true);
    expect(trigger().getAttribute('aria-expanded')).toBe('false');
  });

  it('swaps to the native select when the mode changes, and comes back closed', () => {
    mount(true);
    fire(trigger(), click());
    const mode = stub.listboxSelect as WritableSignal<boolean>;
    mode.set(false);
    fixture.detectChanges();
    expect(el().querySelector('#strategy select')).not.toBeNull();
    mode.set(true);
    fixture.detectChanges();
    expect(trigger().getAttribute('aria-expanded')).toBe('false');
  });
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/form-controls.spec.ts`
Expected: FAIL — the new describe finds no `button.select-trigger` (every older test still passes: without a stub the real `ViewportService` reports `listboxSelect()` false in jsdom).

- [ ] **Step 3: Add the listbox branch to `Select`**

In `frontend/src/app/ui/form-controls.ts`, the imports :1-5 become:

```ts
import {
  ChangeDetectionStrategy, Component, ElementRef, computed, effect, inject, input, model, signal, viewChild,
} from '@angular/core';

import { ViewportService } from './breakpoints';
import { FieldContext, SB_FIELD } from './field';
import { PopoverDismiss, PopoverPanel } from './popover-panel';
```

Replace the whole `sb-select` `@Component({...})` decorator and `export class Select {...}` (:41-82) with the
following. The `@else` branch is today's template, character for character.

```ts
@Component({
  selector: 'sb-select',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [PopoverPanel],
  host: { '[class.in-field]': 'inField' },
  template: `
    @if (listbox()) {
      <label class="field">
        @if (visibleLabel(); as text) {
          <span class="sb-label">{{ text }}</span>
        }
        <button
          #trigger
          type="button"
          class="select-trigger"
          role="combobox"
          aria-haspopup="listbox"
          [attr.aria-expanded]="open()"
          [attr.aria-controls]="listId"
          [attr.aria-activedescendant]="open() && active() >= 0 ? optionId(active()) : null"
          [attr.aria-label]="accessibleName()"
          [disabled]="disabled()"
          (click)="toggle()"
        >
          <span class="select-value">{{ triggerText() }}</span>
        </button>
      </label>
      <!-- Outside the <label>: a click on an option must not also activate the trigger. -->
      <ul
        class="select-list"
        role="listbox"
        [id]="listId"
        [attr.aria-label]="listName()"
        [sbPopoverPanel]="trigger"
        [open]="open()"
        (dismissed)="onDismissed($event)"
      >
        @for (option of choices(); track option.value; let i = $index) {
          <li
            class="select-option"
            role="option"
            [id]="optionId(i)"
            [attr.aria-selected]="option.value === value()"
            [class.active]="i === active()"
            (pointerdown)="$event.preventDefault()"
            (pointermove)="active.set(i)"
            (click)="choose(i)"
          >{{ option.label }}</li>
        }
      </ul>
    } @else {
      <label class="field">
        @if (visibleLabel(); as text) {
          <span class="sb-label">{{ text }}</span>
        }
        <select
          [value]="value()"
          [disabled]="disabled()"
          [attr.aria-label]="accessibleName()"
          (change)="value.set($any($event.target).value)"
        >
          @if (placeholder(); as text) {
            <option value="">{{ text }}</option>
          }
          @for (option of options(); track option.value) {
            <option [value]="option.value" [selected]="option.value === value()">{{ option.label }}</option>
          }
        </select>
      </label>
    }
  `,
  styleUrl: './form-controls.select.component.scss',
})
export class Select {
  readonly value = model<string>('');
  readonly options = input.required<SelectOption[]>();
  readonly label = input<string | null>(null);
  /** Used only when there is no visible label. */
  readonly ariaLabel = input('');
  /** The empty choice — "Any strategy", "All horizons". */
  readonly placeholder = input<string | null>(null);
  readonly disabled = input(false);

  private readonly field = inject(SB_FIELD, { optional: true });
  /** Inside an sb-field the field draws the one label (v246 Handoff 2). */
  protected readonly inField = this.field !== null;
  protected readonly visibleLabel = computed(() => (this.inField ? null : this.label()));
  protected readonly accessibleName = computed(() => controlName(this.field, this.label(), this.ariaLabel()));

  /** v277 §2.2, correction 3: the listbox on a fine pointer at 1024px and
   *  wider, the native select on touch and below 1024px. One injectable
   *  decides it; specs set it through viewportStub(..., { listboxSelect }). */
  private readonly viewport = inject(ViewportService);
  protected readonly listbox = computed(() => this.viewport.listboxSelect());

  protected readonly open = signal(false);
  /** The option aria-activedescendant names; -1 while closed. */
  protected readonly active = signal(-1);
  protected readonly listId = `sb-select-list-${nextControlId++}`;
  private readonly trigger = viewChild<ElementRef<HTMLButtonElement>>('trigger');

  /** What the list offers: the placeholder first (value ''), as the native select does. */
  protected readonly choices = computed<SelectOption[]>(() => {
    const placeholder = this.placeholder();
    return placeholder ? [{ value: '', label: placeholder }, ...this.options()] : this.options();
  });
  protected readonly selectedIndex = computed(() => this.choices().findIndex((o) => o.value === this.value()));
  protected readonly triggerText = computed(() => this.choices()[this.selectedIndex()]?.label ?? '');
  /** The list is named as the trigger is: its accessible name, else the visible label. */
  protected readonly listName = computed(() => this.accessibleName() ?? this.visibleLabel());

  constructor() {
    // Crossing 1024px, a pointer change or disabling closes the list, so it
    // never reappears open when the listbox branch comes back.
    effect(() => {
      if (!this.listbox() || this.disabled()) this.open.set(false);
    });
  }

  protected optionId(index: number): string {
    return `${this.listId}-${index}`;
  }

  protected toggle(): void {
    if (this.open()) this.close(false);
    else this.openList();
  }

  protected openList(at: 'selected' | 'first' | 'last' = 'selected'): void {
    const last = this.choices().length - 1;
    const index = at === 'first' ? 0 : at === 'last' ? last : Math.max(this.selectedIndex(), 0);
    this.active.set(index);
    this.open.set(true);
  }

  protected choose(index: number): void {
    const option = this.choices()[index];
    if (option) this.value.set(option.value);
    this.close(true);
  }

  /** The popover asks; the select closes, refocusing the trigger after Escape (V277-22). */
  protected onDismissed(reason: PopoverDismiss): void {
    this.close(reason === 'escape');
  }

  protected close(refocus: boolean): void {
    this.open.set(false);
    this.active.set(-1);
    if (refocus) this.trigger()?.nativeElement.focus();
  }
}
```

`nextControlId` is the module counter declared above `Select` (:38), shared with the text input and the textarea.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/form-controls.spec.ts --include src/app/ui/popover-panel.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 5: Commit**

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

```bash
git add frontend/src/app/ui/form-controls.ts frontend/src/app/ui/form-controls.spec.ts
git commit -m "feat(ui): sb-select draws a listbox on a fine pointer at 1024px and wider (v277 V277-23)"
```

### Task V277-23b: `sb-select` listbox mode: trigger and list styling

**Model:** sonnet — component SCSS read through compiled-CSS assertions, in the token vocabulary release 1 set.

**Files:**
- Modify: `frontend/src/app/ui/form-controls.select.component.scss` (append after `select:disabled` :44-46)
- Test: `frontend/src/app/ui/form-controls.spec.ts` (inside `describe('sb-select listbox mode (v277 §2.2)', …)` from V277-23, after its last `it`)

**Interfaces:**
- Consumes: the listbox markup from V277-23 (`button.select-trigger`, `span.select-value`, `ul.select-list`, `li.select-option`, `.active`, `[aria-selected]`); `componentCss`, `ruleBody` (exist); the global `.elev-overlay` surface the list carries through `sbPopoverPanel` (V277-22).
- Produces: no new names. The trigger is the native select's twin in the bar (height `var(--control-h)`, width `var(--sb-control-w, auto)`, well `var(--bg)`, `1px solid var(--control-border)`, `var(--panel-inner-radius)`, `var(--text-control)`), so a toolbar does not shift when the mode changes at 1024px.

Split from V277-23 at the 20 KB task cap. No release-1 value is restated: every size, colour and radius reads a token.
The active option takes `--surface-raised` (the table's row hover), the selected one accent text — no `--warn`, so
`warn-readers.spec.ts` is untouched. The trigger keeps `select`'s disabled opacity 0.45 (contrast.spec reads
opacity, not a divider grey).

- [ ] **Step 1: Write the failing test**

In `frontend/src/app/ui/form-controls.spec.ts`, inside `describe('sb-select listbox mode (v277 §2.2)', …)`, after
`it('swaps to the native select when the mode changes, and comes back closed', …)`, add:

```ts
  it('draws the trigger as the select\'s twin and the list from tokens', () => {
    const css = componentCss('app/ui/form-controls.ts', 'sb-select');
    const twin = ruleBody(css, '.select-trigger');
    for (const declaration of [
      'height: var(--control-h)', 'width: var(--sb-control-w, auto)', 'max-width: 100%', 'background: var(--bg)',
      'border: 1px solid var(--control-border)', 'border-radius: var(--panel-inner-radius)',
      'color: var(--text)', 'font-size: var(--text-control)',
    ]) expect(twin, declaration).toContain(declaration);
    expect(ruleBody(css, '.select-trigger:hover:not(:disabled)')).toBe(ruleBody(css, 'select:hover:not(:disabled)'));
    expect(ruleBody(css, '.select-trigger:focus-visible')).toBe(ruleBody(css, 'select:focus-visible'));
    expect(ruleBody(css, '.select-trigger:disabled')).toContain('opacity: 0.45');
    expect(ruleBody(css, '.select-value')).toContain('text-overflow: ellipsis');
  });

  it('lets the list scroll inside the overlay surface, with the active and selected options marked', () => {
    const css = componentCss('app/ui/form-controls.ts', 'sb-select');
    const list = ruleBody(css, '.select-list');
    for (const declaration of ['list-style: none', 'overflow-y: auto', 'max-height: calc(var(--control-h) * 8)']) {
      expect(list, declaration).toContain(declaration);
    }
    // The surface, border and shadow are .elev-overlay's, never restated here.
    expect(list).not.toMatch(/background|border|box-shadow/);
    expect(ruleBody(css, '.select-option.active')).toBe('background: var(--surface-raised);');
    expect(ruleBody(css, ".select-option[aria-selected='true']")).toBe('color: var(--accent);');
  });
```

If `ruleBody` does not find the attribute-selector rule because the compiler rewrote its quotes, read the
compiled text once (`console.log(css)` in a scratch run, then remove it) and use the selector exactly as compiled;
the declaration stays `color: var(--accent);`.

- [ ] **Step 2: Run the test to verify it fails**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/form-controls.spec.ts`
Expected: FAIL — `ruleBody(css, '.select-trigger')` is `''`, so the first `toContain` fails.

- [ ] **Step 3: Style the trigger and the list**

Append to `frontend/src/app/ui/form-controls.select.component.scss`:

```scss
/* v277 §2.2: the listbox mode (fine pointer, 1024px and wider). The
   trigger is the select's twin -- same height, well, border and focus
   ring -- so a bar does not shift when the mode does. */
.select-trigger {
  display: inline-flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-8);
  height: var(--control-h);
  width: var(--sb-control-w, auto);
  max-width: 100%;
  padding: 0 var(--space-8);
  background: var(--bg);
  border: 1px solid var(--control-border);
  border-radius: var(--panel-inner-radius);
  color: var(--text);
  font: inherit;
  font-size: var(--text-control);
  text-align: left;
  cursor: pointer;
  @include transition(border-color);
}
/* The caret the native select draws for itself. */
.select-trigger::after {
  content: '';
  flex: none;
  border-left: 4px solid transparent;
  border-right: 4px solid transparent;
  border-top: 5px solid var(--text-muted);
}
.select-value {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.select-trigger:hover:not(:disabled) {
  border-color: var(--text-muted);
}
.select-trigger:focus-visible {
  outline: 1px solid var(--accent);
  outline-offset: 1px;
}
.select-trigger:disabled {
  opacity: 0.45;
  cursor: default;
}
/* The panel: .elev-overlay (sbPopoverPanel) gives its surface, border,
   radius and shadow; placement is the directive's. */
.select-list {
  list-style: none;
  padding: var(--space-4) 0;
  max-height: calc(var(--control-h) * 8);
  overflow-y: auto;
  font-size: var(--text-control);
}
.select-option {
  padding: var(--space-6) var(--space-8);
  color: var(--text);
  white-space: nowrap;
  cursor: pointer;
}
.select-option.active {
  background: var(--surface-raised);
}
.select-option[aria-selected='true'] {
  color: var(--accent);
}
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/form-controls.spec.ts --include src/app/ui/control-border.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/contrast.spec.ts`
Expected: PASS, 0 failed (`control-border.spec.ts` still reads this stylesheet's `select` rule; `type-gates.spec.ts` and `contrast.spec.ts` are release 1's gates over every stylesheet — no uppercase, no weight, no new text size, no divider-grey text).

- [ ] **Step 5: Commit**

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

```bash
git add frontend/src/app/ui/form-controls.select.component.scss frontend/src/app/ui/form-controls.spec.ts
git commit -m "style(ui): sb-select listbox trigger and list in the desk tokens (v277 V277-23b)"
```

### Task V277-24: `sb-select` listbox keyboard pattern

**Model:** sonnet — the WAI-ARIA select-only combobox keyboard contract with a timed type-ahead; table-driven keys on an existing component.

**Files:**
- Modify: `frontend/src/app/ui/form-controls.ts` (the `Select` imports, its trigger `<button>` in the listbox branch, the class body from V277-23; module helpers above `Select`)
- Test: `frontend/src/app/ui/form-controls.spec.ts` (the vitest import; inside `describe('sb-select listbox mode (v277 §2.2)', …)`, after V277-23b's last `it`)

**Interfaces:**
- Consumes: V277-23's `open`, `active`, `choices`, `selectedIndex`, `optionId`, `openList(at)`, `choose(i)`, `close(refocus)`, the `#trigger` button; the spec's `ListHost`, `LIST_OPTIONS` (`Any strategy` placeholder, RSI, MACD, Bollinger bands, MFI), `mount`, `trigger`, `fire` helpers.
- Produces: `export const TYPEAHEAD_MS = 500;` `Select.onTriggerKey(event: KeyboardEvent): void` (bound to the trigger's `keydown`; delegates to `onListKey` while open), `Select.onListKey(event: KeyboardEvent): void`. No later task consumes them; V277-51's audit opens the listbox with a click.

The keys (WAI-ARIA select-only combobox; focus never leaves the trigger, `aria-activedescendant` moves):

| State | Key | Effect |
|---|---|---|
| closed | ArrowDown, ArrowUp, Enter, Space | open, the selected option active (the first when none) |
| closed | Home / End | open, first / last option active |
| closed | printable character | open, then type-ahead |
| open | ArrowDown / ArrowUp | next / previous option, no wrap, value unchanged |
| open | Home / End | first / last option |
| open | Enter, Space | choose the active option, close, focus stays on the trigger |
| open | Escape | close without choosing; default prevented and propagation stopped, so a drawer around it stays open |
| open | Tab | choose the active option, close, default kept (focus moves on) |
| open | printable character | type-ahead (Space too while a search is building) |

Type-ahead: letters typed within `TYPEAHEAD_MS` of each other build one case-insensitive prefix search from the
active option; the same letter repeated cycles through the options starting with it; no match leaves the active
option where it is. Ctrl, Meta and Alt chords are not typing. Every handled key cancels its default except Tab.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/ui/form-controls.spec.ts`, the vitest import becomes
`import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';` and the `./form-controls` import becomes
`import { Checkbox, Select, TYPEAHEAD_MS, TextArea, TextInput } from './form-controls';`.

Inside `describe('sb-select listbox mode (v277 §2.2)', …)`, after its last `it`, add:

```ts
  /* -- keyboard (V277-24) -- */
  const key = (name: string, init: KeyboardEventInit = {}) =>
    new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true, ...init });
  const press = (name: string, init?: KeyboardEventInit): KeyboardEvent => {
    const event = key(name, init);
    fire(trigger(), event);
    return event;
  };
  const expanded = () => trigger().getAttribute('aria-expanded');
  const activeLabel = () =>
    document.getElementById(trigger().getAttribute('aria-activedescendant') ?? '')?.textContent?.trim() ?? null;

  afterEach(() => vi.useRealTimers());

  it.each(['ArrowDown', 'ArrowUp', 'Enter', ' '])('opens on %j with the selected option active', (name) => {
    mount(true);
    fixture.componentInstance.value.set('bb');
    fixture.detectChanges();
    const event = press(name);
    expect(expanded()).toBe('true');
    expect(event.defaultPrevented).toBe(true);
    expect(activeLabel()).toBe('Bollinger bands');
  });

  it('opens on Home at the first option and on End at the last', () => {
    mount(true);
    press('End');
    expect(activeLabel()).toBe('MFI');
    press('Escape');
    press('Home');
    expect(activeLabel()).toBe('Any strategy');
  });

  it('moves the active option with the arrows, Home and End, without wrapping or choosing', () => {
    mount(true);
    press('ArrowDown');
    expect(activeLabel()).toBe('Any strategy');
    press('ArrowDown');
    expect(activeLabel()).toBe('RSI');
    for (let i = 0; i < 6; i++) press('ArrowDown');
    expect(activeLabel()).toBe('MFI');
    press('ArrowUp');
    expect(activeLabel()).toBe('Bollinger bands');
    press('Home');
    press('ArrowUp');
    expect(activeLabel()).toBe('Any strategy');
    press('End');
    expect(activeLabel()).toBe('MFI');
    expect(fixture.componentInstance.value()).toBe('');
    expect(expanded()).toBe('true');
  });

  it('chooses the active option on Enter or Space and keeps focus on the trigger', () => {
    mount(true);
    trigger().focus();
    press('ArrowDown');
    press('ArrowDown');
    press('ArrowDown');
    const enter = press('Enter');
    expect([fixture.componentInstance.value(), expanded(), enter.defaultPrevented]).toEqual(['macd', 'false', true]);
    expect(document.activeElement).toBe(trigger());
    press('ArrowDown');
    press('ArrowDown');
    press(' ');
    expect([fixture.componentInstance.value(), expanded()]).toEqual(['bb', 'false']);
  });

  it('closes on Escape without choosing, and keeps the key from a drawer around it', () => {
    mount(true);
    trigger().focus();
    let reached = 0;
    const onKey = () => (reached += 1);
    document.addEventListener('keydown', onKey);
    try {
      press('ArrowDown');
      press('ArrowDown');
      const escape = press('Escape');
      expect([expanded(), fixture.componentInstance.value(), escape.defaultPrevented]).toEqual(['false', '', true]);
      expect(document.activeElement).toBe(trigger());
      // ArrowDown twice reached the document; the open-list Escape did not.
      expect(reached).toBe(2);
      // Closed, Escape is not the select's: it keeps its default for a drawer.
      expect(press('Escape').defaultPrevented).toBe(false);
    } finally {
      document.removeEventListener('keydown', onKey);
    }
  });

  it('chooses the active option on Tab and lets focus move on', () => {
    mount(true);
    press('ArrowDown');
    press('ArrowDown');
    press('ArrowDown');
    const tab = press('Tab');
    expect([fixture.componentInstance.value(), expanded(), tab.defaultPrevented]).toEqual(['macd', 'false', false]);
  });

  it('opens on a typed letter and finds options by prefix, one search per pause', () => {
    mount(true);
    vi.useFakeTimers();
    press('b');
    expect([expanded(), activeLabel()]).toEqual(['true', 'Bollinger bands']);
    press('m');
    expect(activeLabel()).toBe('Bollinger bands');
    vi.advanceTimersByTime(TYPEAHEAD_MS);
    press('M');
    expect(activeLabel()).toBe('MFI');
    press('m');
    expect(activeLabel()).toBe('MACD');
    vi.advanceTimersByTime(TYPEAHEAD_MS);
    press('a');
    press('n');
    press('y');
    expect(activeLabel()).toBe('Any strategy');
    expect(fixture.componentInstance.value()).toBe('');
  });

  it('cancels the Space keyup, so the button\'s own click cannot close what keydown opened', () => {
    mount(true);
    press(' ');
    const up = new KeyboardEvent('keyup', { key: ' ', bubbles: true, cancelable: true });
    fire(trigger(), up);
    expect([up.defaultPrevented, expanded()]).toEqual([true, 'true']);
  });

  it('does not treat a shortcut chord as typing', () => {
    mount(true);
    const chord = press('b', { ctrlKey: true });
    expect([expanded(), chord.defaultPrevented]).toEqual(['false', false]);
  });

  it('builds the type-ahead window from one exported constant', () => {
    expect(TYPEAHEAD_MS).toBe(500);
  });

  it('scrolls the active option into view as it moves', () => {
    const scroll = vi.fn();
    const proto = Element.prototype as unknown as { scrollIntoView?: unknown };
    const saved = proto.scrollIntoView;
    proto.scrollIntoView = scroll;
    try {
      mount(true);
      press('End');
      expect(scroll).toHaveBeenLastCalledWith({ block: 'nearest' });
    } finally {
      proto.scrollIntoView = saved;
    }
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/form-controls.spec.ts`
Expected: FAIL — `TYPEAHEAD_MS` is not exported and no key opens the list.

- [ ] **Step 3: Add the keyboard pattern**

In `frontend/src/app/ui/form-controls.ts`:

1. Add `DestroyRef` to the `@angular/core` import (alphabetical after `Component`).

2. Directly after `let nextControlId = 0;` (above `Select`), add:

```ts
/** v277 §2.2: letters typed within this many ms build one type-ahead search. */
export const TYPEAHEAD_MS = 500;

type OpenAt = 'selected' | 'first' | 'last';

/** The keys that open a closed listbox, and where its active option starts. */
const OPEN_KEYS: Readonly<Record<string, OpenAt>> = {
  ArrowDown: 'selected', ArrowUp: 'selected', Enter: 'selected', ' ': 'selected', Home: 'first', End: 'last',
};

/** A key that types a character: one character, no Ctrl, Meta or Alt. */
function isPrintable(event: KeyboardEvent): boolean {
  return event.key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey;
}

/**
 * WAI-ARIA type-ahead: the first option whose label starts with `query`,
 * searching forward from `from` and wrapping. The same letter repeated
 * ("mmm") searches for that one letter from the option after `from`, so
 * repeating it cycles; -1 when nothing matches.
 */
function matchOption(options: readonly SelectOption[], query: string, from: number): number {
  const repeated = [...query].every((char) => char === query[0]);
  const needle = repeated ? query[0] : query;
  const start = repeated ? from + 1 : Math.max(from, 0);
  for (let step = 0; step < options.length; step++) {
    const index = (start + step) % options.length;
    if (options[index].label.toLowerCase().startsWith(needle)) return index;
  }
  return -1;
}
```

3. In the listbox branch of the template, on the trigger `<button>`, after `(click)="toggle()"` add:

```html
          (keydown)="onTriggerKey($event)"
          (keyup)="onTriggerKeyUp($event)"
```

   A button fires `click` from the keyboard too: on Enter's keydown (cancelled above) and on Space's keyup, which
   some engines fire even when Space's keydown was cancelled. Without the keyup guard, Space would open the list on
   keydown and the keyup click would close it again. Add to the class, next to `onTriggerKey`:

```ts
  /** Space activates a button on keyup; the keydown already acted. */
  protected onTriggerKeyUp(event: KeyboardEvent): void {
    if (event.key === ' ') event.preventDefault();
  }
```

4. In `Select`, the `openList` signature uses the alias: `protected openList(at: OpenAt = 'selected'): void {` (body unchanged).

5. Replace `choose` with a `commit` plus `choose` pair:

```ts
  protected choose(index: number): void {
    this.commit(index);
    this.close(true);
  }

  private commit(index: number): void {
    const option = this.choices()[index];
    if (option) this.value.set(option.value);
  }
```

6. In the constructor, after the existing `effect(...)`, add:

```ts
    // The active option stays in view in a list taller than its max-height.
    effect(() => {
      const index = this.active();
      if (!this.open() || index < 0) return;
      document.getElementById(this.optionId(index))?.scrollIntoView?.({ block: 'nearest' });
    });
    inject(DestroyRef).onDestroy(() => this.clearTyped());
```

7. Add, after `close(...)`, at the end of the class:

```ts
  /** The trigger's keydown: open keys while closed, the list's keys while open. */
  onTriggerKey(event: KeyboardEvent): void {
    if (this.open()) {
      this.onListKey(event);
      return;
    }
    const at = OPEN_KEYS[event.key];
    if (at) {
      event.preventDefault();
      this.openList(at);
    } else if (isPrintable(event)) {
      event.preventDefault();
      this.openList();
      this.typeAhead(event.key);
    }
  }

  /** The open list's keys; focus is on the trigger the whole time. */
  onListKey(event: KeyboardEvent): void {
    const move = this.moveFor(event.key);
    if (move !== null) {
      event.preventDefault();
      this.active.set(move);
      return;
    }
    const typingSpace = event.key === ' ' && this.typed !== '';
    const action = typingSpace ? undefined : this.listActions[event.key];
    if (action) {
      action(event);
    } else if (isPrintable(event)) {
      event.preventDefault();
      this.typeAhead(event.key);
    }
  }

  private moveFor(key: string): number | null {
    const last = this.choices().length - 1;
    const moves: Record<string, () => number> = {
      ArrowDown: () => Math.min(this.active() + 1, last),
      ArrowUp: () => Math.max(this.active() - 1, 0),
      Home: () => 0,
      End: () => last,
    };
    return moves[key]?.() ?? null;
  }

  private readonly listActions: Readonly<Record<string, (event: KeyboardEvent) => void>> = {
    Enter: (event) => {
      event.preventDefault();
      this.choose(this.active());
    },
    ' ': (event) => {
      event.preventDefault();
      this.choose(this.active());
    },
    Escape: (event) => {
      // A drawer or dialog around the select must not close on the same key.
      event.preventDefault();
      event.stopPropagation();
      this.close(true);
    },
    // Tab keeps its default: the choice is made and focus moves on.
    Tab: () => {
      this.commit(this.active());
      this.close(false);
    },
  };

  /** Letters typed within TYPEAHEAD_MS of each other, lower-cased. */
  private typed = '';
  private typedTimer: ReturnType<typeof setTimeout> | null = null;

  private typeAhead(key: string): void {
    this.clearTyped(false);
    this.typedTimer = setTimeout(() => this.clearTyped(), TYPEAHEAD_MS);
    this.typed += key.toLowerCase();
    const found = matchOption(this.choices(), this.typed, this.active());
    if (found >= 0) this.active.set(found);
  }

  /** Stops the pending reset; `reset` also empties the search. */
  private clearTyped(reset = true): void {
    if (this.typedTimer !== null) clearTimeout(this.typedTimer);
    this.typedTimer = null;
    if (reset) this.typed = '';
  }
```

`listActions`, `typed` and `typedTimer` are field initialisers: declared after the constructor in the source,
they still run before it (TypeScript emits field initialisers first), and the arrow functions read `this` only
when a key arrives.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/form-controls.spec.ts --include src/app/ui/popover-panel.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 5: Commit**

Run: `git grep -nP "\x08" -- frontend/src frontend/scripts`
Expected: no output.

```bash
git add frontend/src/app/ui/form-controls.ts frontend/src/app/ui/form-controls.spec.ts
git commit -m "feat(ui): sb-select listbox keyboard: arrows, Home, End, type-ahead, Enter, Escape, Tab (v277 V277-24)"
```

