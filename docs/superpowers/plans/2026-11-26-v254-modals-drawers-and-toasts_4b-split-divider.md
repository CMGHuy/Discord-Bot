# v254 Part 4b — Detail core (continued): the split divider, split layout CSS, Esc in the split pane

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v254-modals-drawers-and-toasts-design.md](../specs/2026-11-26-v254-modals-drawers-and-toasts-design.md) (§1.2)
**Index:** [2026-11-26-v254-modals-drawers-and-toasts_0-index.md](2026-11-26-v254-modals-drawers-and-toasts_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and the `## Handoff` decisions bind every task below (here Handoff 11 and 12).

Task V254-13, split off Part 4 (`_4-detail-core.md`) only because that file would pass 1500 lines. Run it after V254-12 and before Part 5. Paths, test commands, jsdom stubs and browser rules are Part 4's: post-v252/v253 paths, `componentCss('app/ui/…')`, `provideMotion(false)`, `node frontend/scripts/ng-test.mjs frontend --include <spec>`, Playwright through `node frontend/scripts/browse.mjs` on a local instance built from `.env`, no credential printed. No task runs the full suite; CI does.

# Phase 4 — Detail core (continued)

### Task V254-13: Split divider: separator, keyboard, limits, persistence, fine pointer only

**Model:** sonnet — a small separator with fixed limits, wired into `sb-split-host`; every value comes from spec §1.2.

Also lands the split layout CSS and the split pane's Esc and focus return,
moved here from V254-12 to keep that task under the size cap (same files;
nothing outside part 4 consumes them before V254-15).

**Files:**
- Create: `frontend/src/app/ui/split-divider.ts`, `frontend/src/app/ui/split-divider.component.scss`, `frontend/src/app/ui/split-divider.spec.ts`
- Modify: `frontend/src/app/ui/split-host.ts`, `frontend/src/app/ui/split-host.component.scss`, `frontend/src/app/ui/split-host.spec.ts`

**Interfaces:**
- Consumes: V254-12 `SplitHost` (its private `width`/`gain` signals, `listPct`, `close()`), `LIST_MIN_PX`; V254-2 `ViewportService.finePointer`, `viewportStub`.
- Produces:
  - `SplitDivider` (`sb-split-divider`): `value = model<number>(SPLIT_DEFAULT)`, `label = input('Resize list and detail')`, `min = input(SPLIT_MIN)` (the list floor in percent; split-host passes the 720px floor); host `role="separator"`, `tabindex="0"`, `aria-orientation="vertical"`, `aria-valuenow` (the list's percent), `aria-valuemin`, `aria-valuemax`, `aria-label`.
  - `SPLIT_MIN = 40`, `SPLIT_MAX = 70`, `SPLIT_STEP = 5`, and `SPLIT_DEFAULT = 60` (moved from `split-host.ts`, which re-exports it); `clampSplit(value: number): number` (rounds, then 40..70); `readSplit(pageKey: string): number` (stored value clamped, else `SPLIT_DEFAULT`; storage that throws gives 60); `writeSplit(pageKey: string, value: number): void` (swallows storage errors); key `sb.split.<pageKey>`.
  - `SplitHost`: divider between list and pane, split mode on a fine pointer only (coarse: fixed 60, storage ignored); Esc in split mode closes and refocuses what was focused at open; drawer mode leaves Escape to the dialog.

`SPLIT_DEFAULT` moves into `split-divider.ts` and `split-host.ts`
re-exports it: the host imports the divider, never the reverse (a cycle puts
`SplitDivider` in its TDZ when the divider spec loads first).

- [ ] **Step 1: Write the failing divider spec**

`frontend/src/app/ui/split-divider.spec.ts`:

```ts
import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { SplitDivider, clampSplit, readSplit, writeSplit } from './split-divider';

@Component({
  imports: [SplitDivider],
  template: `<div class="frame"><sb-split-divider [(value)]="pct" [min]="min()" /></div>`,
})
class Host {
  readonly pct = signal(60);
  readonly min = signal(40);
}

describe('clampSplit, readSplit, writeSplit (spec v254 §1.2)', () => {
  afterEach(() => { localStorage.clear(); vi.restoreAllMocks(); });

  it('rounds and keeps 40..70', () => {
    expect([clampSplit(12), clampSplit(55.4), clampSplit(55.6), clampSplit(99)]).toEqual([40, 55, 56, 70]);
  });

  it('reads 60 when nothing or junk is stored, and a stored value clamped', () => {
    expect(readSplit('trades')).toBe(60);
    localStorage.setItem('sb.split.trades', 'abc');
    expect(readSplit('trades')).toBe(60);
    localStorage.setItem('sb.split.trades', '99');
    expect(readSplit('trades')).toBe(70);
    writeSplit('trades', 45);
    expect(localStorage.getItem('sb.split.trades')).toBe('45');
    expect(readSplit('trades')).toBe(45);
    expect(readSplit('calendar')).toBe(60);
  });

  it('falls back to 60 when storage throws, and never throws on write', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('denied'); });
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('quota'); });
    expect(readSplit('trades')).toBe(60);
    expect(() => writeSplit('trades', 50)).not.toThrow();
  });
});

describe('sb-split-divider (spec v254 §1.2)', () => {
  let fixture: ComponentFixture<Host>;
  const divider = () => (fixture.nativeElement as HTMLElement).querySelector<HTMLElement>('sb-split-divider')!;
  const key = (k: string) => {
    divider().dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true }));
    fixture.detectChanges();
  };
  const pointer = (type: string, clientX: number) => {
    const event = new MouseEvent(type, { clientX, button: 0, bubbles: true });
    Object.defineProperty(event, 'pointerId', { value: 1 });
    divider().dispatchEvent(event);
    fixture.detectChanges();
  };

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
  });

  it('is a focusable vertical separator carrying the list percentage', () => {
    const el = divider();
    expect(el.getAttribute('role')).toBe('separator');
    expect(el.getAttribute('tabindex')).toBe('0');
    expect(el.getAttribute('aria-orientation')).toBe('vertical');
    expect(el.getAttribute('aria-label')).toBe('Resize list and detail');
    expect([el.getAttribute('aria-valuenow'), el.getAttribute('aria-valuemin'), el.getAttribute('aria-valuemax')]).toEqual(['60', '40', '70']);
  });

  it('moves 5% per arrow, jumps with Home and End, and stops at the limits', () => {
    key('ArrowRight');
    expect(fixture.componentInstance.pct()).toBe(65);
    key('ArrowRight');
    key('ArrowRight');
    expect(fixture.componentInstance.pct()).toBe(70);
    key('Home');
    expect(fixture.componentInstance.pct()).toBe(40);
    key('ArrowLeft');
    expect(fixture.componentInstance.pct()).toBe(40);
    key('End');
    expect(divider().getAttribute('aria-valuenow')).toBe('70');
  });

  it('never goes under its min (the list floor)', () => {
    fixture.componentInstance.min.set(52);
    fixture.detectChanges();
    expect(divider().getAttribute('aria-valuemin')).toBe('52');
    key('Home');
    expect(fixture.componentInstance.pct()).toBe(52);
  });

  it('follows a pointer drag against its parent, and only while pressed', () => {
    divider().parentElement!.getBoundingClientRect = () => ({ left: 100, width: 1000 }) as DOMRect;
    pointer('pointermove', 600);
    expect(fixture.componentInstance.pct()).toBe(60);
    pointer('pointerdown', 700);
    pointer('pointermove', 650);
    expect(fixture.componentInstance.pct()).toBe(55);
    pointer('pointermove', 2000);
    expect(fixture.componentInstance.pct()).toBe(70);
    pointer('pointerup', 2000);
    pointer('pointermove', 600);
    expect(fixture.componentInstance.pct()).toBe(70);
  });
});
```

- [ ] **Step 2: Write the failing split-host cases**

`frontend/src/app/ui/split-host.spec.ts`: change the helper to
`function mount(viewport: Viewport, finePointer = false): Host` and its
provider to `useValue: viewportStub(viewport, { finePointer })`; add
`import { componentCss } from './testing/component-css';`; add
`localStorage.clear();` to `afterEach`. Append inside
`describe('sb-split-host …')`:

```ts
  it('remembers the split per page on a fine pointer; no divider and a fixed 60 on a coarse one', () => {
    localStorage.setItem('sb.split.test', '65');
    mount('xl', true);
    resize(1500);
    open('a');
    const divider = q<HTMLElement>('sb-split-divider')!;
    expect(divider.getAttribute('aria-valuenow')).toBe('65');
    expect(q<HTMLElement>('sb-split-host')!.style.getPropertyValue('--split-list')).toBe('65');
    divider.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }));
    fixture.detectChanges();
    expect(localStorage.getItem('sb.split.test')).toBe('70');
    TestBed.resetTestingModule();
    mount('xl');
    resize(1500);
    open('a');
    expect(q<HTMLElement>('sb-split-host')!.style.getPropertyValue('--split-list')).toBe('60');
    expect(q('sb-split-divider')).toBeNull();
  });

  it('floors the divider at the 720px list minimum', () => {
    mount('xl', true);
    resize(1500);
    open('a');
    expect(q('sb-split-divider')!.getAttribute('aria-valuemin')).toBe('48');
  });

  it('closes on Esc in split mode and returns focus to where it was', () => {
    const host = mount('lg');
    resize(1280);
    const opener = q<HTMLButtonElement>('.opener')!;
    opener.focus();
    open('b');
    q('.pane .detail')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
    fixture.detectChanges();
    expect([host.sel.selected(), host.closes]).toEqual([null, 1]);
    expect(document.activeElement).toBe(opener);
    expect(layout().foldLive()).toBe(false);
  });

  it('leaves Escape to the dialog in drawer mode', () => {
    const host = mount('md');
    resize(1000);
    open('b');
    q('sb-drawer .detail')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
    fixture.detectChanges();
    expect([host.sel.selected(), host.closes]).toEqual(['b', 0]);
  });

  it('lays the split out list-then-pane with the list share from --split-list', () => {
    const css = componentCss('app/ui/split-host.ts').replace(/\s+/g, ' ');
    expect(css).toMatch(/:host\(\.split\.open\) \{[^}]*display: flex/);
    expect(css).toMatch(/:host\(\.split\.open\) \.list \{[^}]*flex: 0 0 calc\(var\(--split-list\) \* 1%\)/);
    expect(css).toMatch(/\.pane \{[^}]*position: sticky;[^}]*min-width: 0/);
    expect(css).toMatch(/\.step, \.close \{[^}]*min-height: var\(--control-h\)/);
  });
```

1500px at `xl`: `ceil(720 * 100 / 1500)` = 48.

- [ ] **Step 3: Run them to see them fail**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/split-divider.spec.ts --include src/app/ui/split-host.spec.ts
```
Expected: FAIL — `./split-divider` missing; no divider, no Esc handling, no split CSS.

- [ ] **Step 4: Implement the divider**

`frontend/src/app/ui/split-divider.ts`:

```ts
import { ChangeDetectionStrategy, Component, ElementRef, inject, input, model } from '@angular/core';

/** The list's share of the split, in percent (§1.2); re-exported by split-host.ts. */
export const SPLIT_DEFAULT = 60;
export const SPLIT_MIN = 40;
export const SPLIT_MAX = 70;
export const SPLIT_STEP = 5;

export function clampSplit(value: number): number {
  return Math.min(SPLIT_MAX, Math.max(SPLIT_MIN, Math.round(value)));
}

const storageKey = (pageKey: string) => `sb.split.${pageKey}`;

/** A page's remembered list share; 60 when absent, junk or storage is unavailable. */
export function readSplit(pageKey: string): number {
  try {
    const raw = localStorage.getItem(storageKey(pageKey));
    const value = raw === null ? Number.NaN : Number(raw);
    return Number.isFinite(value) ? clampSplit(value) : SPLIT_DEFAULT;
  } catch {
    return SPLIT_DEFAULT;
  }
}

export function writeSplit(pageKey: string, value: number): void {
  try {
    localStorage.setItem(storageKey(pageKey), String(clampSplit(value)));
  } catch {
    // Private mode or a full quota: the split is simply not remembered.
  }
}

const KEY_STEPS: Readonly<Record<string, (value: number, min: number) => number>> = {
  ArrowLeft: (value) => value - SPLIT_STEP,
  ArrowRight: (value) => value + SPLIT_STEP,
  Home: (_value, min) => min,
  End: () => SPLIT_MAX,
};

/** The split view's divider (spec v254 §1.2): a separator valued in the list's
 *  percent; ←/→ 5%, Home/End to the limits, a drag follows the pointer. */
@Component({
  selector: 'sb-split-divider',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './split-divider.component.scss',
  host: {
    role: 'separator',
    tabindex: '0',
    'aria-orientation': 'vertical',
    '[attr.aria-valuenow]': 'value()',
    '[attr.aria-valuemin]': 'min()',
    '[attr.aria-valuemax]': 'max',
    '[attr.aria-label]': 'label()',
    '(keydown)': 'onKeydown($event)',
    '(pointerdown)': 'onPointerDown($event)',
    '(pointermove)': 'onPointerMove($event)',
    '(pointerup)': 'dragging = false',
    '(pointercancel)': 'dragging = false',
  },
  template: '',
})
export class SplitDivider {
  readonly value = model<number>(SPLIT_DEFAULT);
  readonly label = input('Resize list and detail');
  readonly min = input(SPLIT_MIN);
  protected readonly max = SPLIT_MAX;
  protected dragging = false;
  private readonly el = inject<ElementRef<HTMLElement>>(ElementRef).nativeElement;

  protected onKeydown(event: KeyboardEvent): void {
    const step = KEY_STEPS[event.key];
    if (!step) return;
    event.preventDefault();
    this.set(step(this.value(), this.min()));
  }

  protected onPointerDown(event: PointerEvent): void {
    if (event.button !== 0) return;
    this.dragging = true;
    this.el.setPointerCapture?.(event.pointerId);
    event.preventDefault();
  }

  protected onPointerMove(event: PointerEvent): void {
    const box = this.el.parentElement?.getBoundingClientRect();
    if (!this.dragging || !box || box.width <= 0) return;
    this.set(((event.clientX - box.left) / box.width) * 100);
  }

  private set(value: number): void {
    const next = Math.max(this.min(), clampSplit(value));
    if (next !== this.value()) this.value.set(next);
  }
}
```

`frontend/src/app/ui/split-divider.component.scss`:

```scss
@use 'sb' as *;

/* 44px hit area taking no width (overlaps each pane by 22px); fine pointer only, so not --hit-min. */
:host {
  position: relative;
  z-index: 1;
  flex: none;
  align-self: stretch;
  width: 44px;
  margin-inline: -22px;
  cursor: col-resize;
  touch-action: none;
}
:host::after {
  content: '';
  position: absolute;
  inset-block: 0;
  left: 50%;
  width: 2px;
  transform: translateX(-50%);
  background: transparent;
  @include transition(background-color);
}
:host(:hover)::after,
:host(:focus-visible)::after { background: var(--accent); }
```

- [ ] **Step 5: Wire it into the host, with Esc and focus return**

`frontend/src/app/ui/split-host.ts`: delete the `SPLIT_DEFAULT` constant and
its comment, add `export { SPLIT_DEFAULT } from './split-divider';`, import
`linkedSignal` and `SPLIT_DEFAULT, SplitDivider, SPLIT_MAX, SPLIT_MIN,
readSplit, writeSplit` from `./split-divider`; add `SplitDivider` to `imports`. Add to `host`:
`'(keydown.escape)': 'onEscape($event)'`. In the template, between the
`.list` div and `<section class="pane" …>` (inside the split branch, inside
`@if (selection().selected(); as id)`):

```html
@if (viewport.finePointer()) {
  <sb-split-divider [value]="listPct()" [min]="dividerMin()" (valueChange)="onSplit($event)" />
}
```

In the class: make `viewport` `protected` (the template reads it); replace
`protected readonly listPct = signal(SPLIT_DEFAULT);` and the width sum in
`mode` with:

```ts
  /** The list's share: remembered per page on a fine pointer, fixed at 60 on touch (§1.2). */
  protected readonly listPct = linkedSignal(() =>
    this.viewport.finePointer() ? readSplit(this.pageKey()) : SPLIT_DEFAULT);
  private readonly totalWidth = computed(() => this.width() + (this.viewport.viewport() === 'lg' ? this.gain() : 0));
  /** The divider never takes the list under its 720px floor. */
  protected readonly dividerMin = computed(() =>
    Math.min(SPLIT_MAX, Math.max(SPLIT_MIN, Math.ceil((LIST_MIN_PX * 100) / Math.max(1, this.totalWidth())))));
  private opener: Element | null = null;

  readonly mode = computed<SplitMode>(() => splitMode(this.viewport.viewport(), this.totalWidth(), this.listPct()));
```

(`listPct`, `totalWidth`, `dividerMin` and `mode` are declared after
`viewport`, `width` and `gain`.) In the constructor, after the claim effect:

```ts
    effect(() => {
      const open = this.selection().selected() !== null;
      untracked(() => { this.opener = open ? (this.opener ?? document.activeElement) : null; });
    });
```

Replace `close()` and add `onSplit` and `onEscape`:

```ts
  /** ✕, Esc, the vanished Close, or the drawer's own close: one path. */
  protected close(): void {
    const opener = this.opener;
    const split = this.mode() === 'split';
    this.opener = null;
    this.selection().clear();
    this.layout.release(this);
    this.closed.emit();
    if (split && opener instanceof HTMLElement && opener.isConnected) opener.focus();
  }

  protected onSplit(value: number): void {
    this.listPct.set(value);
    writeSplit(this.pageKey(), value);
  }

  /** Split view only: the drawer's dialog owns Escape and its own focus return. */
  protected onEscape(event: Event): void {
    if (this.mode() !== 'split' || this.selection().selected() === null || event.defaultPrevented) return;
    event.preventDefault();
    this.close();
  }
```

`frontend/src/app/ui/split-host.component.scss`, after the `:host` rule:

```scss
.list { min-width: 0; }

/* v254 §1.2: from 1440 the detail sits beside the list; --split-list is the list's percent. */
:host(.split.open) { display: flex; align-items: flex-start; }
:host(.split.open) .list { flex: 0 0 calc(var(--split-list) * 1%); }

.pane {
  position: sticky;
  top: var(--topbar-h);
  display: flex;
  flex: 1 1 0;
  flex-direction: column;
  min-width: 0;
  max-height: calc(100dvh - var(--topbar-h));
  border-left: 1px solid var(--border);
  background: var(--surface);
}
/* The same header as sb-drawer's, so a detail reads the same in both forms. */
.pane header {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: baseline;
  gap: var(--space-10);
  padding: var(--space-10) var(--panel-pad);
  border-bottom: 1px solid var(--border);
}
.pane h2 { font-family: var(--font-sans); font-size: var(--text-subhead); font-weight: 600; letter-spacing: normal; }
.stepper { display: inline-flex; margin-left: auto; }
.step,
.close {
  min-width: var(--control-h);
  min-height: var(--control-h);
  padding: 0 var(--space-6);
  background: none;
  border: 0;
  color: var(--text-muted);
  line-height: 1;
  cursor: pointer;
}
.step:hover:not(:disabled),
.close:hover { color: var(--text); }
.step:disabled { opacity: 0.4; cursor: default; }
.pane-body { flex: 1 1 auto; min-height: 0; padding: var(--panel-pad); overflow-y: auto; }
.vanished { display: flex; flex-direction: column; align-items: flex-start; gap: var(--space-10); color: var(--text-muted); }
```

If v252 renamed `--topbar-h` (`git grep -n "topbar-h:" frontend/src`), use
its name; never a px literal.

- [ ] **Step 6: Run the specs and the style gates**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/split-divider.spec.ts --include src/app/ui/split-host.spec.ts \
  --include src/app/ui/style-rules.spec.ts --include src/app/ui/scss-foundation.spec.ts
```
Expected: PASS, every V254-12 case unchanged. Measure both new `.scss`
files compressed, as in V254-11b Step 5: each well under 5120 bytes.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/ui/split-divider.ts frontend/src/app/ui/split-divider.component.scss frontend/src/app/ui/split-divider.spec.ts
git commit -m "feat(ui): sb-split-divider -- separator with 5% keys, 40-70% limits, per-page memory (V254-13)"
git add frontend/src/app/ui/split-host.ts frontend/src/app/ui/split-host.component.scss frontend/src/app/ui/split-host.spec.ts
git commit -m "feat(ui): split view layout, divider on a fine pointer, Esc returns focus to the list (V254-13)"
```

V254-16 checks the divider in the browser at 1440 and 1920.

