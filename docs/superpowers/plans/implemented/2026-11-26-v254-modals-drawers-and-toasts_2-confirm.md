# v254 Part 2 — Confirm dialog: `requireHold`, focus on Cancel, two-step, hold fill, every call site explicit, source gate

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v254-modals-drawers-and-toasts-design.md](../specs/2026-11-26-v254-modals-drawers-and-toasts-design.md) (§2)
**Index:** [2026-11-26-v254-modals-drawers-and-toasts_0-index.md](2026-11-26-v254-modals-drawers-and-toasts_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Review Focus`, `## Parallelisation`, the task ledger and the `## Handoff` decisions (6, 7, 18 above all) bind every task below.

Tasks V254-4..V254-7. Run strictly in id order, after V254-3 (which edits
`confirm-dialog.component.scss`). Every frontend path is the
**post-v252/v253** form: the template stays inline in `ui/confirm-dialog.ts`,
its styles live in `ui/confirm-dialog.component.scss` (v252), and
`MotionService` exposes `animate(): boolean` only (V253-4; the exit call is
`playExit(element, 'sb-fade-out', this.motion.animate(), …)`). Line numbers
quoted from `main` shift after v252/v253: **find every site by its title**.
Frontend specs run with
`node frontend/scripts/ng-test.mjs frontend --include <spec>` (path relative to
`frontend/`). No task runs the full suite or the whole frontend run; CI does.

**Transient between V254-4 and V254-7 (known, accepted):** `requireHold` is
`input.required`, so until every site carries `[requireHold]` an AOT build
fails ("Required input 'requireHold' … must be specified") and a spec that
opens a not-yet-converted site's dialog throws NG0950. V254-4..V254-6 run only
the specs they name; V254-7 converts the last sites, runs the build and every
site spec. Never "fix" the transient by giving `requireHold` a default.

Test conventions used below: `installDialogPolyfill()` before any `<dialog>`;
fake timers as `vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })`
and `vi.useRealTimers()` in `afterEach`; jsdom has no reliable `PointerEvent`,
so pointer tests dispatch `new MouseEvent('pointerdown', { bubbles: true, button: 0 })`
(the handlers read `button` only). A keyboard or assistive-tech activation is
a click with `detail: 0`; a mouse or touch click carries `detail >= 1`
(index Handoff 18).

# Phase 2 — Confirm dialog

### Task V254-4: Confirm: `requireHold`, focus on Cancel, two-step arm, timer hygiene

**Model:** sonnet — one component's state machine with every branch pinned by the tests below; no cross-module design.

**Files:**
- Modify: `frontend/src/app/ui/confirm-dialog.ts` (inputs, template, arm state, guarded emit, focus, destroy hook)
- Modify (v252 creates it): `frontend/src/app/ui/confirm-dialog.component.scss` (`.sr-only`, `.actions button` hit width)
- Modify: `frontend/src/app/ui/controls.spec.ts` (`Host` and `DangerHost` fixtures gain `[requireHold]`; new `HoldHost`; new describe)
- Create: `frontend/src/app/ui/testing/confirm.ts`
- Create: `frontend/src/app/ui/testing/confirm.spec.ts`

**Interfaces:**
- Consumes: V254-3's `confirm-dialog.component.scss` (backdrop rule; leave it alone); v253 `MotionService.animate()`; existing `Button` (`sb-button`, host `[class]` = its variant — static template classes merge with it), `FocusTrap`, `DIALOG_CLOSING_EVENT`, `playExit`; v252 `componentCss`.
- Produces (ledger):
  - `ConfirmDialog.requireHold = input.required<boolean>()`
  - `export const HOLD_MS = 1200;` `export const ARM_MS = 5000;` (`ui/confirm-dialog.ts`)
  - `ConfirmDialog.armed: Signal<boolean>` (public, read-only)
  - `export function armedLabel(confirmLabel: string): string`
  - confirm button carries class `confirm` (and `armed` while armed), cancel button class `cancel`; live text `span.arm-status.sr-only[aria-live=polite]`, outside every button
  - `confirmButton(root: ParentNode): HTMLButtonElement` and `confirmTwoStep(root: ParentNode, fixture: ComponentFixture<unknown>): void` in `ui/testing/confirm.ts`
  - private `clearTimers(): void` and `emitConfirmed(): void` on `ConfirmDialog`, which V254-5 extends (hold timers) and reuses (hold completion); `HoldHost` in `controls.spec.ts`, which V254-5 reuses

Why: spec §2 and index Handoff 18. Every site states whether a destructive
action needs a hold (made mandatory by `input.required` here and by V254-7's
source gate). This task builds the path every user can reach — keyboard and
assistive tech — and the safety rails; V254-5 adds the pointer hold. Until
V254-5 lands, a mouse click (`detail >= 1`) on a hold dialog does nothing:
intended, the hold owns pointer presses.

Behaviour to build:

| Event | `requireHold() === false` | `requireHold() === true` |
|---|---|---|
| click, any `detail` | `emitConfirmed()` | — |
| click, `detail >= 1` | — | ignored (the pointer hold owns it, V254-5) |
| click, `detail === 0`, not armed | — | arm: `armed` true, label and live text become `armedLabel(confirmLabel())`, `setTimeout(() => this.clearTimers(), ARM_MS)` |
| click, `detail === 0`, armed | — | `emitConfirmed()` |
| `ARM_MS` passes | — | disarm (label back, live text empty) |

`emitConfirmed()` always calls `clearTimers()` first, then emits only when
the component is not destroyed, `!closing()`, the native dialog is `open`
and `!working()`. `clearTimers()` clears the arm timer and sets `armed`
false; it runs from `onClosed()`, from `requestClose()`, from the open
effect whenever it opens or closes the native dialog, and from a
`DestroyRef.onDestroy` hook that also sets a private `destroyed = true`.

Focus: after `showModal()` the open effect schedules
`afterNextRender(() => this.cancelButton()?.nativeElement.focus(), { injector: this.injector })`
with `cancelButton = viewChild<ElementRef<HTMLButtonElement>>('cancel')`.
`FocusTrap` already focuses the first focusable (today Cancel), so the
focus test may pass before the change; it pins the rule against a future
reorder. Enter on the focused Cancel cancels natively (Handoff 18).

- [ ] **Step 1: Write the failing tests in `ui/controls.spec.ts`**

First keep the existing cases compiling against the required input: the
`Host` template's `<sb-confirm-dialog` gains `[requireHold]="holdRequired()"`
with `readonly holdRequired = signal(false);` on `Host`, and `DangerHost`'s
gains `[requireHold]="false"`. No existing assertion changes. Merge
`ARM_MS` and `armedLabel` into the file's existing `./confirm-dialog` import
and add `import { componentCss } from './testing/component-css';`. Then add,
after `DangerHost`'s describe:

```ts
@Component({
  imports: [ConfirmDialog],
  template: `
    @if (shown()) {
      <sb-confirm-dialog
        [open]="open()"
        title="Restart the bot"
        consequence="Open trades keep their stops; the scan pauses for about a minute."
        confirmLabel="Restart"
        [requireHold]="hold()"
        [working]="working()"
        (confirmed)="onConfirmed()"
        (cancelled)="onCancelled()"
      />
    }
  `,
})
class HoldHost {
  readonly shown = signal(true);
  readonly open = signal(true);
  readonly hold = signal(true);
  readonly working = signal(false);
  confirmed = 0;
  cancelled = 0;
  onConfirmed(): void { this.confirmed += 1; }
  onCancelled(): void { this.cancelled += 1; }
}

describe('ConfirmDialog requireHold: focus and two-step (v254 §2)', () => {
  let fixture: ComponentFixture<HoldHost>;
  const root = () => fixture.nativeElement as HTMLElement;
  const confirm = () => root().querySelector<HTMLButtonElement>('sb-confirm-dialog button.confirm')!;
  const cancel = () => root().querySelector<HTMLButtonElement>('sb-confirm-dialog button.cancel')!;
  const status = () => root().querySelector<HTMLElement>('sb-confirm-dialog .arm-status')!;
  const press = (detail: number) => {
    confirm().dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, detail }));
    fixture.detectChanges();
  };

  beforeEach(() => {
    installDialogPolyfill();
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(HoldHost);
    fixture.detectChanges();
  });
  afterEach(() => vi.useRealTimers());

  it('formats the armed label from the confirm label', () => {
    expect(armedLabel('Restart')).toBe('Confirm restart — press again');
    expect(armedLabel('Force reset')).toBe('Confirm force reset — press again');
    expect(armedLabel('Confirm')).toBe('Confirm — press again');
    expect(armedLabel('  ')).toBe('Confirm — press again');
  });

  it('puts focus on Cancel when it opens', async () => {
    vi.useRealTimers();
    await fixture.whenStable();
    expect(document.activeElement).toBe(cancel());
  });

  it('keeps Cancel first and Confirm last, the live text outside both', () => {
    const buttons = [...root().querySelectorAll('sb-confirm-dialog button')];
    expect(buttons.at(0)).toBe(cancel());
    expect(buttons.at(-1)).toBe(confirm());
    expect(status().closest('button')).toBeNull();
    expect(status().getAttribute('aria-live')).toBe('polite');
    expect(confirm().textContent!.trim()).toBe('Restart');
  });

  it('confirms on any click when no hold is required', () => {
    fixture.componentInstance.hold.set(false);
    fixture.detectChanges();
    press(1);
    press(0);
    expect(fixture.componentInstance.confirmed).toBe(2);
  });

  it('arms on a keyboard press and says so, without confirming', () => {
    press(0);
    const text = 'Confirm restart — press again';
    expect(confirm().textContent!.trim()).toBe(text);
    expect(confirm().classList).toContain('armed');
    expect(status().textContent!.trim()).toBe(text);
    expect(fixture.componentInstance.confirmed).toBe(0);
  });

  it('confirms on a second keyboard press inside ARM_MS', () => {
    press(0);
    vi.advanceTimersByTime(ARM_MS - 1);
    press(0);
    expect(fixture.componentInstance.confirmed).toBe(1);
    expect(confirm().classList).not.toContain('armed');
  });

  it('disarms after ARM_MS, so the next press arms again', () => {
    press(0);
    vi.advanceTimersByTime(ARM_MS);
    fixture.detectChanges();
    expect(confirm().textContent!.trim()).toBe('Restart');
    expect(status().textContent!.trim()).toBe('');
    press(0);
    expect(fixture.componentInstance.confirmed).toBe(0);
  });

  it('ignores a pointer click on a hold dialog', () => {
    press(1);
    press(1);
    expect(fixture.componentInstance.confirmed).toBe(0);
    expect(confirm().classList).not.toContain('armed');
  });

  it('drops the arm when the dialog closes, and does not carry it into the next open', () => {
    press(0);
    fixture.componentInstance.open.set(false);
    fixture.detectChanges();
    expect(vi.getTimerCount()).toBe(0);
    fixture.componentInstance.open.set(true);
    fixture.detectChanges();
    press(0);
    expect(fixture.componentInstance.confirmed).toBe(0);
    expect(confirm().classList).toContain('armed');
  });

  it('never confirms once the native dialog has closed', () => {
    press(0);
    cancel().click();
    fixture.detectChanges();
    press(0);
    press(0);
    expect(fixture.componentInstance.confirmed).toBe(0);
    expect(fixture.componentInstance.cancelled).toBe(1);
  });

  it('never confirms while working', () => {
    fixture.componentInstance.working.set(true);
    fixture.detectChanges();
    press(0);
    press(0);
    expect(fixture.componentInstance.confirmed).toBe(0);
  });

  it('leaves no timer behind when destroyed while armed', () => {
    press(0);
    fixture.componentInstance.shown.set(false);
    fixture.detectChanges();
    expect(vi.getTimerCount()).toBe(0);
  });

  it('gives both buttons the touch hit width', () => {
    const css = componentCss('app/ui/confirm-dialog.ts').replace(/\s+/g, ' ');
    expect(css).toMatch(/\.actions button(\[[^\]]+\])? \{ min-width: var\(--hit-min\); \}/);
  });
});
```

In 'never confirms once the native dialog has closed', `HoldHost.open` stays
true, so the button is still rendered while the native dialog is closed —
exactly the guard under test. If `whenStable` in the focus test hangs on the
real-timer switch, replace it with `TestBed.tick()`.
`vi.getTimerCount()` counts every faked `setTimeout`; if Angular's zoneless
scheduler leaves one of its own pending, assert instead that advancing
`ARM_MS * 2` (V254-5: `HOLD_MS * 2`) emits nothing — never loosen the
no-emit assertion itself.

- [ ] **Step 2: Write the failing helper spec `ui/testing/confirm.spec.ts`**

```ts
import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { installDialogPolyfill } from '../../testing/dialog-polyfill';
import { ConfirmDialog } from '../confirm-dialog';
import { confirmButton, confirmTwoStep } from './confirm';

@Component({
  imports: [ConfirmDialog],
  template: `
    <sb-confirm-dialog [open]="false" title="Other" consequence="Closed." [requireHold]="true" />
    <sb-confirm-dialog [open]="open()" title="Delete" consequence="Gone for good." confirmLabel="Delete"
      [requireHold]="hold()" (confirmed)="onConfirmed()" />
  `,
})
class TwoDialogs {
  readonly open = signal(true);
  readonly hold = signal(true);
  confirmed = 0;
  onConfirmed(): void { this.confirmed += 1; }
}

describe('confirm test helpers (v254)', () => {
  let fixture: ComponentFixture<TwoDialogs>;
  const root = () => fixture.nativeElement as HTMLElement;

  beforeEach(() => {
    installDialogPolyfill();
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(TwoDialogs);
    fixture.detectChanges();
  });

  it('finds the confirm button of the open dialog only', () => {
    expect(confirmButton(root()).textContent!.trim()).toBe('Delete');
  });

  it('finds it from a dialog element as root too', () => {
    const dialog = root().querySelectorAll('sb-confirm-dialog dialog')[1];
    expect(confirmButton(dialog).textContent!.trim()).toBe('Delete');
  });

  it('throws a readable error when no dialog is open', () => {
    fixture.componentInstance.open.set(false);
    fixture.detectChanges();
    expect(() => confirmButton(root())).toThrow(/no open sb-confirm-dialog/);
  });

  it('confirms a hold dialog through the two-step path, once', () => {
    confirmTwoStep(root(), fixture);
    expect(fixture.componentInstance.confirmed).toBe(1);
  });

  it('refuses a dialog that does not require a hold', () => {
    fixture.componentInstance.hold.set(false);
    fixture.detectChanges();
    expect(() => confirmTwoStep(root(), fixture)).toThrow(/did not arm/);
  });
});
```

(The last case confirms once on the first press before throwing; it asserts
only the throw.)

- [ ] **Step 3: Run both specs to verify they fail**

Run:
```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/controls.spec.ts --include src/app/ui/testing/confirm.spec.ts
```
Expected: FAIL — `armedLabel`/`ARM_MS` not exported, `./confirm` missing,
`button.confirm` not found. 'puts focus on Cancel' may already pass (see Why).

- [ ] **Step 4: Implement in `ui/confirm-dialog.ts`**

Template: Cancel gets `#cancel` and `class="cancel"`; Confirm gets
`class="confirm"`, `[class.armed]="armed()"`,
`[attr.data-hold]="requireHold() ? '' : null"`,
`(click)="onConfirmClick($event)"` (replacing `confirmed.emit()`) and the text
`{{ armed() ? armedText() : confirmLabel() }}`. After `</sb-control-row>`,
still inside `[sbFocusTrap]`:
`<span class="arm-status sr-only" aria-live="polite">{{ armed() ? armedText() : '' }}</span>`.

Module-level exports and class members (names fixed; bodies per the table):

```ts
export const HOLD_MS = 1200;
export const ARM_MS = 5000;

/** v254 §2: "Confirm restart — press again". A blank or default "Confirm"
 *  label is not repeated. */
export function armedLabel(confirmLabel: string): string {
  const verb = confirmLabel.trim().toLowerCase();
  return verb === '' || verb === 'confirm' ? 'Confirm — press again' : `Confirm ${verb} — press again`;
}

// in ConfirmDialog:
readonly requireHold = input.required<boolean>();
private readonly armedState = signal(false);
readonly armed: Signal<boolean> = this.armedState.asReadonly();
protected readonly armedText = computed(() => armedLabel(this.confirmLabel()));
private readonly cancelButton = viewChild<ElementRef<HTMLButtonElement>>('cancel');
private readonly injector = inject(Injector);
private armTimer: ReturnType<typeof setTimeout> | null = null;
private destroyed = false;

protected onConfirmClick(event: MouseEvent): void { /* the table above */ }
private arm(): void { /* armedState true; armTimer = setTimeout(() => this.clearTimers(), ARM_MS) */ }
private clearTimers(): void { /* clearTimeout(armTimer); armTimer = null; armedState false */ }
private emitConfirmed(): void { /* clearTimers(); the four guards; confirmed.emit() */ }
```

Constructor: `inject(DestroyRef).onDestroy(() => { this.destroyed = true; this.clearTimers(); });`.
The open effect calls `untracked(() => this.clearTimers())` in both branches
and, after `element.showModal()`, schedules the `afterNextRender` focus.
`requestClose()` calls `this.clearTimers()` before `closing.set(true)`;
`onClosed()` calls it before `cancelled.emit()`. Every function stays under
complexity 15.

Extend the class doc comment with one sentence: "v254 §2: `requireHold` is
required at every call site; a hold dialog confirms by a 1.2s pointer hold or
by two activations within 5s."

- [ ] **Step 5: Styles in `ui/confirm-dialog.component.scss`**

Append (V254-3's backdrop rule stays as is):

```scss
// v254 §2: both buttons reach 44px on touch -- sb-button's min-height is
// --control-h (44px there); the width needs the same floor.
.actions button { min-width: var(--hit-min); }

// The armed announcement is spoken, not shown: the button already says it.
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  white-space: nowrap;
}
```

- [ ] **Step 6: Write `ui/testing/confirm.ts`**

```ts
import { ComponentFixture } from '@angular/core/testing';

/** The confirm button of the topmost open sb-confirm-dialog under `root`
 *  (a page, a host element, or the dialog itself). */
export function confirmButton(root: ParentNode): HTMLButtonElement {
  const found = [...root.querySelectorAll<HTMLButtonElement>('sb-confirm-dialog dialog[open] button.confirm')].at(-1);
  if (!found) throw new Error('confirmButton: no open sb-confirm-dialog under this root');
  return found;
}

/** v254 §2: confirm a [requireHold]="true" dialog the keyboard way -- two
 *  activations (click detail 0) within ARM_MS. Throws when the first press
 *  does not arm, so a spec cannot silently pass against a no-hold site. */
export function confirmTwoStep(root: ParentNode, fixture: ComponentFixture<unknown>): void {
  const press = () => {
    confirmButton(root).dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, detail: 0 }));
    fixture.detectChanges();
  };
  press();
  if (!confirmButton(root).classList.contains('armed')) {
    throw new Error('confirmTwoStep: the first press did not arm -- is [requireHold] true here?');
  }
  press();
}
```

- [ ] **Step 7: Run the specs to verify they pass**

Run:
```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/controls.spec.ts --include src/app/ui/testing/confirm.spec.ts \
  --include src/app/ui/elevation.spec.ts
```
Expected: PASS, every pre-existing `controls.spec.ts` case unchanged (`.at(-1)`
still finds Confirm; the danger-variant classes still sit on it). Pin the
hit-width regex to the form v252's compiled output really has (scoped or
not) and drop the optional group. `hint.spec.ts`, `page.spec.ts` and the site
specs throw NG0950 until V254-6/V254-7 — expected (header note); do not run
them here.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/app/ui/confirm-dialog.ts frontend/src/app/ui/confirm-dialog.component.scss frontend/src/app/ui/controls.spec.ts
git commit -m "feat(ui): confirm dialog requireHold, focus on Cancel, two-step arm with timers cleared on close (V254-4)"
git add frontend/src/app/ui/testing/confirm.ts frontend/src/app/ui/testing/confirm.spec.ts
git commit -m "test(ui): confirmButton and confirmTwoStep helpers for hold dialogs (V254-4)"
```

### Task V254-5: Confirm: pointer hold fill, reduced-motion steps, destroy safety

**Model:** sonnet — timer-driven pointer handling on the state V254-4 built, fully pinned by fake-timer tests; one CSS fill.

**Files:**
- Modify: `frontend/src/app/ui/confirm-dialog.ts` (hold state, pointer handlers, `span.hold-fill` / `span.hold-step`)
- Modify (v252 creates it): `frontend/src/app/ui/confirm-dialog.component.scss` (hold button and fill)
- Modify: `frontend/src/app/ui/controls.spec.ts` (new describe on V254-4's `HoldHost`)

**Interfaces:**
- Consumes: V254-4 `HOLD_MS`, `ConfirmDialog.clearTimers()`/`emitConfirmed()` (private, same class), `HoldHost` and its `hold`/`open`/`shown`/`working` signals, the `data-hold` attribute on `button.confirm`; v253 `MotionService.animate()` and `provideMotion(animate: boolean | 'live')` (`ui/motion/motion.service.ts`; the test default is `false`); v253 token `--dur-draw: 1200ms`; v252 `transition-list(...)`, `componentCss`, `compileScssFile`.
- Produces (ledger): `export const HOLD_STEPS = ['33%', '66%', 'done'] as const;` `ConfirmDialog.holdProgress: Signal<number>` (0..1, the fill's target: 1 as soon as a full-motion hold starts — CSS runs it over `--dur-draw` — or 1/3, 2/3, 1 per reduced-motion step; 0 when idle or cancelled); `span.hold-fill` (aria-hidden, full motion only), `span.hold-step` (aria-hidden, reduced motion only, while holding); class `holding` on `button.confirm` while a hold runs.

Why: spec §2 pointer path. Pressing the confirm button of a hold dialog fills
a bar over 1.2s; releasing, cancelling or leaving early empties it. Under
reduced motion the fill becomes a stepped label (index Handoff 5: TS-driven,
no second `prefers-reduced-motion` block). Review Focus 1: a dialog destroyed
mid-hold or mid-arm must never emit.

Behaviour:

| Event on `button.confirm` | Effect |
|---|---|
| `pointerdown`, primary button (`button === 0`), `requireHold()`, not `working()`, not `closing()` | `cancelHold()`; `holding` true; full motion: `holdProgress` 1 and `setTimeout(emitConfirmed, HOLD_MS)`; reduced: three timers at `HOLD_MS / 3 * (i + 1)` setting `holdStep` to `HOLD_STEPS[i]` and `holdProgress` to `(i + 1) / 3`, the last one also calling `emitConfirmed()` |
| `pointerdown`, any other case | nothing |
| `pointerup`, `pointercancel`, `pointerleave` | `cancelHold()`: clear hold timers, `holding` false, `holdProgress` 0, `holdStep` null |
| `contextmenu` while `requireHold()` | `preventDefault()` (a long press on touch must not open the OS menu) |
| the click after a press (`detail >= 1`) | ignored — V254-4 already does this |

`clearTimers()` (V254-4) now also calls `cancelHold()`, so close, destroy,
a confirm and an arm timeout all empty the fill. Pick exactly one of the two
paths at `pointerdown` from `this.motion.animate()`.

- [ ] **Step 1: Write the failing tests in `ui/controls.spec.ts`**

Merge `HOLD_MS` and `HOLD_STEPS` into the `./confirm-dialog` import (and
`compileScssFile` from `./testing/compile-scss`). Add after V254-4's describe:

```ts
describe('ConfirmDialog requireHold: pointer hold (v254 §2)', () => {
  let fixture: ComponentFixture<HoldHost>;
  const root = () => fixture.nativeElement as HTMLElement;
  const confirm = () => root().querySelector<HTMLButtonElement>('sb-confirm-dialog button.confirm')!;
  const dialog = () =>
    fixture.debugElement.query(By.directive(ConfirmDialog)).componentInstance as ConfirmDialog;
  const pointer = (type: string, button = 0) => {
    confirm().dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, button }));
    fixture.detectChanges();
  };
  const after = (ms: number) => {
    vi.advanceTimersByTime(ms);
    fixture.detectChanges();
  };
  function mount(animate: boolean): void {
    installDialogPolyfill();
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), provideMotion(animate)],
    });
    fixture = TestBed.createComponent(HoldHost);
    fixture.detectChanges();
  }
  afterEach(() => vi.useRealTimers());

  it('confirms a hold only once HOLD_MS has passed', () => {
    mount(true);
    pointer('pointerdown');
    expect(confirm().classList).toContain('holding');
    after(HOLD_MS - 1);
    expect(fixture.componentInstance.confirmed).toBe(0);
    after(1);
    expect(fixture.componentInstance.confirmed).toBe(1);
  });

  it.each(['pointerup', 'pointercancel', 'pointerleave'])('cancels and empties on %s', (type) => {
    mount(true);
    pointer('pointerdown');
    after(HOLD_MS / 2);
    pointer(type);
    expect(dialog().holdProgress()).toBe(0);
    expect(confirm().classList).not.toContain('holding');
    after(HOLD_MS);
    expect(fixture.componentInstance.confirmed).toBe(0);
  });

  it('ignores a secondary button, a no-hold dialog and a working one', () => {
    mount(true);
    pointer('pointerdown', 2);
    expect(confirm().classList).not.toContain('holding');
    fixture.componentInstance.working.set(true);
    fixture.detectChanges();
    pointer('pointerdown');
    expect(confirm().classList).not.toContain('holding');
    fixture.componentInstance.working.set(false);
    fixture.componentInstance.hold.set(false);
    fixture.detectChanges();
    pointer('pointerdown');
    after(HOLD_MS);
    expect(fixture.componentInstance.confirmed).toBe(0);
  });

  it('does not count the click that ends a completed hold', () => {
    mount(true);
    pointer('pointerdown');
    after(HOLD_MS);
    confirm().dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 }));
    expect(fixture.componentInstance.confirmed).toBe(1);
  });

  it('fills a bar under full motion, with no stepped label', () => {
    mount(true);
    const fill = confirm().querySelector<HTMLElement>('span.hold-fill')!;
    expect(fill.getAttribute('aria-hidden')).toBe('true');
    expect(fill.style.getPropertyValue('--hold')).toBe('0');
    pointer('pointerdown');
    expect(dialog().holdProgress()).toBe(1);
    expect(fill.style.getPropertyValue('--hold')).toBe('1');
    expect(confirm().querySelector('span.hold-step')).toBeNull();
    expect(confirm().textContent!.trim()).toBe('Restart');
  });

  it('steps the label 33%, 66%, done under reduced motion, then confirms', () => {
    mount(false);
    expect(confirm().querySelector('span.hold-fill')).toBeNull();
    pointer('pointerdown');
    const step = () => confirm().querySelector<HTMLElement>('span.hold-step');
    after(HOLD_MS / 3);
    expect(step()!.textContent!.trim()).toBe(HOLD_STEPS[0]);
    expect(step()!.getAttribute('aria-hidden')).toBe('true');
    expect(dialog().holdProgress()).toBeCloseTo(1 / 3);
    after(HOLD_MS / 3);
    expect(step()!.textContent!.trim()).toBe('66%');
    expect(fixture.componentInstance.confirmed).toBe(0);
    after(HOLD_MS / 3);
    expect(fixture.componentInstance.confirmed).toBe(1);
  });

  it('never emits after the dialog closes mid-hold', () => {
    mount(true);
    pointer('pointerdown');
    after(HOLD_MS / 2);
    fixture.componentInstance.open.set(false);
    fixture.detectChanges();
    expect(vi.getTimerCount()).toBe(0);
    after(HOLD_MS);
    expect(fixture.componentInstance.confirmed).toBe(0);
  });

  it('emits nothing when destroyed mid-hold or while armed', () => {
    mount(false);
    pointer('pointerdown');
    after(HOLD_MS / 3);
    fixture.componentInstance.shown.set(false);
    fixture.detectChanges();
    expect(vi.getTimerCount()).toBe(0);
    after(HOLD_MS);
    expect(fixture.componentInstance.confirmed).toBe(0);

    fixture.componentInstance.shown.set(true);
    fixture.detectChanges();
    confirm().dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 0 }));
    fixture.detectChanges();
    fixture.componentInstance.shown.set(false);
    fixture.detectChanges();
    expect(vi.getTimerCount()).toBe(0);
    expect(fixture.componentInstance.confirmed).toBe(0);
  });

  it('blocks the long-press menu on a hold button only', () => {
    mount(true);
    const menu = new MouseEvent('contextmenu', { bubbles: true, cancelable: true });
    confirm().dispatchEvent(menu);
    expect(menu.defaultPrevented).toBe(true);
    fixture.componentInstance.hold.set(false);
    fixture.detectChanges();
    const plain = new MouseEvent('contextmenu', { bubbles: true, cancelable: true });
    confirm().dispatchEvent(plain);
    expect(plain.defaultPrevented).toBe(false);
  });

  it('runs the fill over --dur-draw, which is HOLD_MS, and adds no reduced-motion block', () => {
    const css = componentCss('app/ui/confirm-dialog.ts').replace(/\s+/g, ' ');
    expect(HOLD_MS).toBe(1200);
    expect(compileScssFile('styles/_tokens.scss')).toMatch(/--dur-draw: 1200ms/);
    expect(css).toMatch(/\.hold-fill[^{]*\{[^}]*transform: scaleX\(var\(--hold, 0\)\)/);
    expect(css).toMatch(/\.holding[^{]*\.hold-fill[^{]*\{[^}]*transition: transform var\(--dur-draw\) linear/);
    expect(css).not.toContain('prefers-reduced-motion');
  });
});
```

`By` comes from `@angular/platform-browser` (add the import if the file lacks
it). If v253 keeps `--dur-draw` in another partial than `_tokens.scss`,
compile that partial instead (`git grep -n "dur-draw:" frontend/src/styles`). The `vi.getTimerCount()` fallback
from V254-4 Step 1 applies here too.

- [ ] **Step 2: Run the spec to verify it fails**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/controls.spec.ts`
Expected: FAIL — `HOLD_STEPS` not exported, no `holding` class, no
`span.hold-fill`; V254-4's cases still pass.

- [ ] **Step 3: Implement in `ui/confirm-dialog.ts`**

Members (bodies per the Behaviour table):

```ts
export const HOLD_STEPS = ['33%', '66%', 'done'] as const;
type HoldStep = (typeof HOLD_STEPS)[number];

// in ConfirmDialog:
private readonly holdProgressState = signal(0);
/** The fill's target, 0..1 (see the ledger). */
readonly holdProgress: Signal<number> = this.holdProgressState.asReadonly();
protected readonly holding = signal(false);
protected readonly holdStep = signal<HoldStep | null>(null);
protected readonly fill = computed(() => this.requireHold() && this.motion.animate());
private holdTimers: ReturnType<typeof setTimeout>[] = [];

protected onHoldStart(event: PointerEvent): void { /* guards, cancelHold(), one of the two paths */ }
protected cancelHold(): void { /* clear holdTimers, reset the three signals */ }
protected onContextMenu(event: Event): void { if (this.requireHold()) event.preventDefault(); }
```

`clearTimers()` gains a first line `this.cancelHold();`. The confirm button
gets `[class.holding]="holding()"`, `(pointerdown)="onHoldStart($event)"`,
`(pointerup)="cancelHold()"`, `(pointercancel)="cancelHold()"`,
`(pointerleave)="cancelHold()"`, `(contextmenu)="onContextMenu($event)"`, and
inside it, after the label text:

```html
@if (fill()) { <span class="hold-fill" aria-hidden="true" [style.--hold]="holdProgress()"></span> }
@if (!fill() && holdStep(); as step) { <span class="hold-step" aria-hidden="true">{{ step }}</span> }
```

The label text node stays first and unchanged, so `textContent.trim()` is the
plain label whenever no hold runs (the sites' specs find buttons by label).
If `[style.--hold]` does not bind in Angular 21, use
`[attr.style]="'--hold:' + holdProgress()"` and adjust the fill test.

- [ ] **Step 4: Styles in `ui/confirm-dialog.component.scss`**

```scss
// v254 §2: the hold. The fill grows left to right over --dur-draw (1200ms
// = HOLD_MS) while pressed and empties at once on release -- no transition
// outside .holding. Reduced motion never renders it (a TS-stepped label
// replaces it), so no second prefers-reduced-motion block exists.
.confirm[data-hold] {
  position: relative;
  overflow: hidden;
  touch-action: none;
  user-select: none;
  -webkit-touch-callout: none;
}
.hold-fill {
  position: absolute;
  inset: 0;
  background: currentColor;
  opacity: 0.22;
  transform: scaleX(var(--hold, 0));
  transform-origin: left center;
  pointer-events: none;
}
.holding .hold-fill { @include transition-list(transform var(--dur-draw) linear); }
.hold-step { margin-left: var(--space-6); font-variant-numeric: tabular-nums; }
```

`button.confirm` is an element of this component's template, so these
encapsulated selectors reach it.

- [ ] **Step 5: Run the specs to verify they pass**

Run:
```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/controls.spec.ts --include src/app/ui/testing/confirm.spec.ts \
  --include src/app/ui/elevation.spec.ts --include src/app/ui/motion-css.spec.ts
```
Expected: PASS (`motion-css.spec.ts` still finds exactly one
`prefers-reduced-motion` block in `src/`).

- [ ] **Step 6: Budget**

```bash
node -e "const s=require('./frontend/node_modules/sass');console.log(s.compile('frontend/src/app/ui/confirm-dialog.component.scss',{loadPaths:['frontend/src/styles'],style:'compressed'}).css.length)"
```
Expected: well under 5120 bytes (the `anyComponentStyle` warn line).

- [ ] **Step 7: Look at it**

With a local instance built from `.env` and the persistent profile signed in
(`node frontend/scripts/browse.mjs login --base <local>`; no credential on
the command line), open the Gallery's "Halt trading" demo (`/ui`, hold since
V254-6 — until then any hold host works) at 1440 and 390 and press-and-hold
the confirm button by hand in a headed Playwright window: the bar fills left
to right in about 1.2s and confirms; releasing early empties it at once.
Record "hold checked at 1440 and 390" in the commit body.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/app/ui/confirm-dialog.ts frontend/src/app/ui/confirm-dialog.component.scss frontend/src/app/ui/controls.spec.ts
git commit -m "feat(ui): 1.2s pointer hold on hold confirms, stepped label under reduced motion, nothing emitted after close or destroy (V254-5)"
```

### Task V254-6: `[requireHold]` at the system, users, risk, tuning, watchlist and gallery sites

**Model:** sonnet — one attribute per site from a fixed table, plus spec clicks moved to an existing helper; no design choice left open.

**Files:**
- Modify: `frontend/src/app/workspaces/system/system.ts` + `system.spec.ts`
- Modify: `frontend/src/app/workspaces/system/users-tab.ts` + `users-tab.spec.ts`
- Modify: `frontend/src/app/workspaces/risk/risk.ts` + `risk.spec.ts`
- Modify: `frontend/src/app/workspaces/analytics/tabs/tuning.ts` + `tuning.spec.ts`
- Modify: `frontend/src/app/workspaces/watchlist/watchlist.ts` + `watchlist.spec.ts` (one pin test; no spec clicks Remove's confirm)
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts` + `gallery.spec.ts` (one pin test; no spec clicks a demo confirm)

**Interfaces:**
- Consumes: V254-4 `ConfirmDialog.requireHold` (required input), `confirmTwoStep(root: ParentNode, fixture: ComponentFixture<unknown>)` from `ui/testing/confirm.ts`; V254-5's hold (pointer users of these sites now hold for 1.2s).
- Produces: nothing new. After this task 12 of the 17 production sites carry `[requireHold]` (index Handoff 6 rows 1, 2, 4–12, 17); V254-7 does the other 5 and adds the gate.

Why: spec §2 ("every call site decides") and index Handoff 6, which fixes
each value; Q1 and Q2 are ruled `false` by the partner and the controller.
A spec that clicks the confirm of a hold site moves to `confirmTwoStep()`
(index Handoff 7) — the helper throws unless the first press arms, so every
converted click also pins that site's `true`. A site that stays `false` keeps
its plain `.click()`, which would stop confirming if the site became `true`,
so the existing click pins the `false`. Cancel clicks stay plain.

Values (find each tag by its title; main's line numbers shift after v252/v253):

| File | Title | `[requireHold]` | Reason (template comment for `false` only) |
|---|---|---|---|
| `analytics/tabs/tuning.ts` | Delete this proposal? | `true` | |
| `analytics/tabs/tuning.ts` | Stage these parameters? | `false` | `<!-- v254 §2: no hold -- staging creates a proposal, and deleting it undoes that -->` |
| `gallery/gallery.ts` | Delete this? | `true` | |
| `gallery/gallery.ts` | Clear the demo log? | `true` | |
| `gallery/gallery.ts` | Halt trading? | `true` | |
| `gallery/gallery.ts` | Delete this demo row? | `true` | |
| `risk/risk.ts` | `dialogTitle()` | `true` | |
| `system/system.ts` | Restart the bot | `true` | |
| `system/system.ts` | Clear the log | `true` | |
| `system/system.ts` | Discard unsaved settings? | `false` | `<!-- v254 §2: no hold -- a navigation guard; nothing saved is lost (partner, 2026-11-27) -->` |
| `system/users-tab.ts` | `'Delete ' + …username` | `true` | |
| `watchlist/watchlist.ts` | Remove from the watchlist | `false` | `<!-- v254 §2: no hold -- membership only; re-adding restores the ticker -->` |

Each tag gets `[requireHold]="true"` or `[requireHold]="false"` on its own
line directly after its `title`/`[title]` line; the `false` sites get their
comment on the line above `<sb-confirm-dialog`. No other attribute changes.

Every spec below gains this pin helper next to its other helpers (import
`By` from `@angular/platform-browser` and `ConfirmDialog` from
`../../ui/confirm-dialog`, or `../../../ui/confirm-dialog` from
`analytics/tabs/`, where missing):

```ts
/** v254 §2: title -> requireHold for every rendered sb-confirm-dialog. */
const holds = (fixture: ComponentFixture<unknown>) => Object.fromEntries(
  fixture.debugElement.queryAll(By.directive(ConfirmDialog))
    .map((d) => d.componentInstance as ConfirmDialog)
    .map((d) => [d.title(), d.requireHold()]),
);
```

`sb-confirm-dialog` renders closed, so the pin needs no dialog open; only a
tag inside an `@if` needs its state reached first.

- [ ] **Step 1: Move the hold-site clicks and add the pins (specs first)**

`workspaces/system/system.spec.ts` (`import { confirmTwoStep } from '../../ui/testing/confirm';`
— do not import `confirmButton`, the file has its own `confirmButton(el, label)`):
- 'clear log' test: `confirmButton(el, 'Clear').click();` → `confirmTwoStep(el, fixture);`
- 'puts Restart bot in the header on Scan …' test: keep
  `const confirm = confirmButton(el, 'Restart'); expect(confirm.classList).toContain('danger-quiet');`
  and replace `confirm.click();` with `confirmTwoStep(el, fixture);`
- 'Discard changes' (main ~226) and 'Cancel' (~238) clicks stay plain.
- new test, using the Restart test's set-up (`mount('scan')`, settings
  flushed with `settingsPayload(true)`, `settle`):

```ts
it('holds Restart and Clear, not the Discard guard (v254 §2)', async () => {
  const { fixture } = await mount('scan');
  const backend = TestBed.inject(HttpTestingController);
  TestBed.inject(SystemStore).loadSettings();
  backend.expectOne('/api/v1/system/settings').flush(settingsPayload(true));
  await settle(fixture);
  expect(holds(fixture)).toMatchObject({
    'Restart the bot': true,
    'Clear the log': true,
    'Discard unsaved settings?': false,
  });
});
```
If one of the three is behind an `@if` on the Scan tab, pin it in the test
that reaches its state with `expect(holds(fixture)['<title>']).toBe(<value>)`.

`workspaces/system/users-tab.spec.ts` (`import { confirmTwoStep } from '../../ui/testing/confirm';`):
the three `dialogButton('Delete').click();` lines (main ~104, ~116, ~161)
become `confirmTwoStep(el(), fixture);`; both `dialogButton('Cancel').click();`
stay. New test:

```ts
it('holds the account delete (v254 §2)', async () => {
  await mount([user()]);
  expect(Object.values(holds(fixture))).toEqual([true]);
});
```

`workspaces/risk/risk.spec.ts` (`import { confirmTwoStep } from '../../ui/testing/confirm';`):
- 'asks through the solid danger dialog …': after the existing
  `expect(dialog.dangerVariant()).toBe('danger');` add
  `expect(dialog.requireHold()).toBe(true);` (this file needs no `holds`
  helper — it already reads the instance).
- 'reports a failed toggle …':
  `[...el.querySelectorAll<HTMLButtonElement>('sb-confirm-dialog button')].at(-1)!.click();`
  → `confirmTwoStep(el, fixture);`. Grep the file for any other
  `sb-confirm-dialog button` click and convert it the same way.

`workspaces/analytics/tabs/tuning.spec.ts` (`import { confirmTwoStep } from '../../../ui/testing/confirm';`):
- 'names what a delete removes …': `[...dialogs[0].querySelectorAll('button')].at(-1)!.click();`
  → `confirmTwoStep(dialogs[0], fixture);`
- the Propose test keeps `[...dialogs[1].querySelectorAll('button')].at(-1)!.click();`
  (row 2 is `false`).
- new test:

```ts
it('holds Delete, not Propose (v254 §2)', () => {
  const { fixture } = render(storeStub({ proposals: signal([proposalRow({ filename: 'rsi-2.json', strategy: 'RSI' })]) }));
  expect(holds(fixture)).toEqual({ 'Delete this proposal?': true, 'Stage these parameters?': false });
});
```

`workspaces/watchlist/watchlist.spec.ts`, in the describe whose `fixture`
comes from `render()` (it holds 'labels the remove control for screen
readers'):

```ts
it('removes without a hold: membership only (v254 §2, Handoff 6 Q2)', () => {
  expect(holds(fixture)).toEqual({ 'Remove from the watchlist': false });
});
```

`workspaces/gallery/gallery.spec.ts`:

```ts
it('demos every destructive confirm with a hold (v254 §2)', () => {
  const { fixture } = mount();
  expect(holds(fixture)).toEqual({
    'Delete this?': true,
    'Clear the demo log?': true,
    'Halt trading?': true,
    'Delete this demo row?': true,
  });
});
```
If a demo tag sits behind an `@if` that `mount()` does not reach, open its
demo first (as the existing 'demos the header action …' test does) and pin
it there.

- [ ] **Step 2: Run the six specs to verify they fail**

Run:
```bash
node frontend/scripts/ng-test.mjs frontend \
  --include src/app/workspaces/system/system.spec.ts --include src/app/workspaces/system/users-tab.spec.ts \
  --include src/app/workspaces/risk/risk.spec.ts --include src/app/workspaces/analytics/tabs/tuning.spec.ts \
  --include src/app/workspaces/watchlist/watchlist.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts
```
Expected: FAIL — NG0950 "requireHold is required" wherever a test opens a
dialog, and the new pins fail.

- [ ] **Step 3: Add the attribute at the twelve sites**

Per the Values table: one `[requireHold]` line per tag, three template
comments. Nothing else in these six component files changes.

- [ ] **Step 4: Run the six specs to verify they pass**

Run the Step 2 command. Expected: PASS. A failure in a converted click means
the site is not `true` or the click path picked a different dialog (system
renders three; pass the open dialog's element instead of `el` if needed); a
failure in a kept plain click means the site wrongly became `true`.

- [ ] **Step 5: Check no confirm click was missed in these six specs**

```bash
git grep -n "sb-confirm-dialog button\|dialogButton('Delete')\|confirmButton(el, 'Clear')\|confirmButton(el, 'Restart')" -- \
  frontend/src/app/workspaces/system frontend/src/app/workspaces/risk frontend/src/app/workspaces/analytics \
  frontend/src/app/workspaces/watchlist frontend/src/app/workspaces/gallery
```
Expected: only lookups that do not end in `.click()` on a hold site (the
Restart variant assertion, the Propose click, class checks).

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/system frontend/src/app/workspaces/risk frontend/src/app/workspaces/analytics/tabs/tuning.ts \
  frontend/src/app/workspaces/analytics/tabs/tuning.spec.ts
git commit -m "feat(ui): requireHold at the system, users, risk and tuning confirms; specs confirm through the two-step path (V254-6)"
git add frontend/src/app/workspaces/watchlist/watchlist.ts frontend/src/app/workspaces/watchlist/watchlist.spec.ts \
  frontend/src/app/workspaces/gallery/gallery.ts frontend/src/app/workspaces/gallery/gallery.spec.ts
git commit -m "feat(ui): requireHold at the watchlist remove (no hold) and the gallery demos (V254-6)"
```
Check `git status` first: only the twelve listed files may be staged.

### Task V254-7: `[requireHold]` at dashboard and trades, spec fixtures, the source gate

**Model:** sonnet — the last five sites from a fixed table, two fixtures, and a small regex gate with its own unit tests.

**Files:**
- Modify: `frontend/src/app/workspaces/dashboard/dashboard.ts` + `dashboard.spec.ts`
- Modify: `frontend/src/app/workspaces/trades/trades.ts` + `trades.spec.ts`
- Modify: `frontend/src/app/workspaces/trades/trade-detail.ts` + `trade-detail.spec.ts`
- Modify: `frontend/src/app/ui/hint.spec.ts`, `frontend/src/app/ui/page.spec.ts` (fixtures gain `[requireHold]="false"`)
- Modify: `frontend/src/app/ui/controls.spec.ts` — only if Step 6 finds a fixture V254-4 missed (expected: no edit)
- Modify: `frontend/src/app/ui/testing/confirm.ts` + `confirm.spec.ts` (`confirmTagsMissingHold`)
- Create: `frontend/src/app/ui/confirm-usage.spec.ts`

**Interfaces:**
- Consumes: V254-4 `ConfirmDialog.requireHold`, `confirmTwoStep(root, fixture)`, `ui/testing/confirm.ts`; V254-6's twelve converted sites; existing `allSources(): { name: string; source: string }[]` (`ui/testing/all-sources.ts`: every non-spec `.ts`/`.css`/`.html` under `src/`, names relative to `src/`, e.g. `app/ui/button.ts`); V254-1's census `logs/v254/confirm-sites.txt` (17 rows).
- Produces (ledger): `export function confirmTagsMissingHold(name: string, source: string): string[]` in `ui/testing/confirm.ts` — one `"<name>:<line>"` (1-based line of the tag's `<`) per `<sb-confirm-dialog …>` tag with no `[requireHold]=` binding; `ui/confirm-usage.spec.ts`, the source gate over every non-spec `.ts` under `src/app/`.

Why: spec §2 — "a source-scan spec fails any `<sb-confirm-dialog` without an
explicit `[requireHold]`, so every call site decides" — and index Handoff 6
rows 3, 13–16. `input.required` already makes the AOT build refuse a
missing binding, but JIT specs only fail when a test happens to open that
dialog; the gate fails at once, names the file and line, and stays true for
sites added later. Spec fixtures (`*.spec.ts`) are outside the gate — the
fixtures carry the attribute anyway because NG0950 would throw — and
`title-usage.spec.ts`'s `<sb-confirm-dialog` is a string inside a test, not a
fixture: unchanged.

Values (find each tag by its title):

| File | Title binding | `[requireHold]` |
|---|---|---|
| `dashboard/dashboard.ts` | `[title]="closeAllTitle()"` | `true` (closes trades) |
| `trades/trades.ts` | `[title]="confirmTitle()"` | `true` (close/delete a trade) |
| `trades/trades.ts` | `[title]="bulkTitle()"` | `true` (bulk clear) |
| `trades/trades.ts` | `title="Reset while the kill switch is tripped"` | `true` (killswitch reset) |
| `trades/trade-detail.ts` | `[title]="confirmTitle()"` | `true` (close/delete a trade) |

Each gets `[requireHold]="true"` on its own line directly after its title
line; nothing else changes. (`trades.ts` keeps mounting `sb-trade-drawer`
until V254-16 — do not touch it here.)

- [ ] **Step 1: Write the failing helper tests in `ui/testing/confirm.spec.ts`**

Add `confirmTagsMissingHold` to the `./confirm` import and append:

```ts
describe('confirmTagsMissingHold (v254 §2 gate)', () => {
  it('passes a tag with a bound requireHold, either value', () => {
    expect(confirmTagsMissingHold('a.ts', '<sb-confirm-dialog title="x" [requireHold]="true" />')).toEqual([]);
    expect(confirmTagsMissingHold('a.ts', '<sb-confirm-dialog\n  [requireHold]="false"\n  title="x"\n/>')).toEqual([]);
  });

  it('reports a missing binding with the line the tag starts on', () => {
    const src = 'template: `\n  <p>hi</p>\n  <sb-confirm-dialog\n    title="Restart"\n    (confirmed)="go()"\n  />\n`';
    expect(confirmTagsMissingHold('app/x.ts', src)).toEqual(['app/x.ts:3']);
  });

  it('reads past a ">" inside a quoted attribute value', () => {
    const src = '<sb-confirm-dialog (confirmed)="a > b && go()" [requireHold]="true" />\n'
      + '<sb-confirm-dialog [title]="n > 1 ? \'Delete them\' : \'Delete it\'" />';
    expect(confirmTagsMissingHold('y.ts', src)).toEqual(['y.ts:2']);
  });

  it('wants a binding, not a static attribute', () => {
    expect(confirmTagsMissingHold('z.ts', '<sb-confirm-dialog requireHold="true" title="x" />')).toEqual(['z.ts:1']);
  });

  it('reports every offender in one file and ignores the selector string', () => {
    const src = "selector: 'sb-confirm-dialog',\n<sb-confirm-dialog title=\"a\" />\n<sb-confirm-dialog title=\"b\"></sb-confirm-dialog>";
    expect(confirmTagsMissingHold('w.ts', src)).toEqual(['w.ts:2', 'w.ts:3']);
  });
});
```

- [ ] **Step 2: Write the failing gate `ui/confirm-usage.spec.ts`**

```ts
import { describe, expect, it } from 'vitest';

import { allSources } from './testing/all-sources';
import { confirmTagsMissingHold } from './testing/confirm';

/* v254 §2: every <sb-confirm-dialog> in production code says whether its
 * action needs a hold. A missing [requireHold] fails here with file:line,
 * before any build or page spec meets it. Spec fixtures are out of scope
 * (allSources() skips *.spec.ts); they bind it anyway, or NG0950 throws. */
describe('sb-confirm-dialog call sites (v254 §2)', () => {
  const sources = allSources().filter((s) => s.name.startsWith('app/') && s.name.endsWith('.ts'));

  it('walks the whole app, not an empty directory', () => {
    expect(sources.length).toBeGreaterThan(200);
  });

  it('finds at least the 17 production sites of the v254 census', () => {
    const tags = sources.reduce((n, s) => n + (s.source.match(/<sb-confirm-dialog\b/g) ?? []).length, 0);
    expect(tags).toBeGreaterThanOrEqual(17);
  });

  it('binds [requireHold] at every one of them', () => {
    expect(sources.flatMap((s) => confirmTagsMissingHold(s.name, s.source))).toEqual([]);
  });
});
```

Set the file-count floor from reality: run
`git ls-files 'frontend/src/app/*.ts' | grep -vc '\.spec\.ts$'` once and use
a round number safely below it (the `200` above is the expected order; keep
it if the count is well above).

- [ ] **Step 3: Move the dashboard click and add the trades pins (specs)**

`workspaces/dashboard/dashboard.spec.ts` (`import { confirmTwoStep } from '../../ui/testing/confirm';`):
in `describe('Dashboard v85 close-all')` replace the helper

```ts
const clickConfirm = (el: HTMLElement) =>
  [...el.querySelectorAll<HTMLButtonElement>('sb-confirm-dialog button')].at(-1)!.click();
```

with

```ts
// v254 §2: closing trades needs a hold; specs confirm the keyboard way.
const clickConfirm = (fixture: ComponentFixture<Dashboard>) =>
  confirmTwoStep(fixture.nativeElement as HTMLElement, fixture);
```

and change every `clickConfirm(el)` in that describe to `clickConfirm(fixture)`
(`git grep -n "clickConfirm(" -- frontend/src/app/workspaces/dashboard/dashboard.spec.ts`).
Update the helper's lead comment: the confirm button is now found by its
`confirm` class through `ui/testing/confirm.ts`, not by position.

Add to the same describe:

```ts
it('holds the close-all confirm (v254 §2)', async () => {
  const fixture = await loaded({ lifecycle: { ACTIVE: 2, PARTIAL: 1 } as never });
  const dialog = fixture.debugElement.query(By.directive(ConfirmDialog)).componentInstance as ConfirmDialog;
  expect(dialog.requireHold()).toBe(true);
});
```

`workspaces/trades/trades.spec.ts` and `workspaces/trades/trade-detail.spec.ts`
click no confirm today (assert dialog text only); each gains this helper and
one pin (titles are computed and may be equal while idle, so compare values,
not a title map):

```ts
const holdValues = (fixture: ComponentFixture<unknown>) =>
  fixture.debugElement.queryAll(By.directive(ConfirmDialog))
    .map((d) => (d.componentInstance as ConfirmDialog).requireHold());

// trades.spec.ts
it('holds the trade, bulk-clear and force-reset confirms (v254 §2)', () => {
  expect(holdValues(mountPage())).toEqual([true, true, true]);
});

// trade-detail.spec.ts
it('holds the close/delete confirm (v254 §2)', () => {
  const { fixture } = mount();
  expect(holdValues(fixture)).toEqual([true]);
});
```

Add `By` (`@angular/platform-browser`) and `ConfirmDialog`
(`../../ui/confirm-dialog`) imports where missing. If `mountPage()` renders a
confirm only inside an `@if`, reach that state first (as 'confirms a bulk
clear from the header …' does) and pin it there.

`ui/hint.spec.ts`: the fixture template
`<sb-confirm-dialog [open]="true" title="Close AAPL" consequence="The paper trade closes at the last price." />`
gains `[requireHold]="false"` before ` />`. `ui/page.spec.ts`: its
`<sb-confirm-dialog` fixture gains `[requireHold]="false"` on its own line
after `title="Restart the bot?"`. Neither fixture's subject is the hold.

- [ ] **Step 4: Run to verify they fail**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/testing/confirm.spec.ts --include src/app/ui/confirm-usage.spec.ts \
  --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/workspaces/trades/trades.spec.ts \
  --include src/app/workspaces/trades/trade-detail.spec.ts
```
Expected: FAIL — `confirmTagsMissingHold` not exported; NG0950 in the
dashboard and trades specs; the gate would list the five sites below.

- [ ] **Step 5: Implement `confirmTagsMissingHold` in `ui/testing/confirm.ts`**

```ts
// A tag runs to the first ">" outside a quoted attribute value (an event
// binding may hold "a > b"). Same shape as V254-1's census regex.
const CONFIRM_TAG = /<sb-confirm-dialog\b((?:[^>"']|"[^"]*"|'[^']*')*)>/g;
const HOLD_BINDING = /\[requireHold\]\s*=/;

export function confirmTagsMissingHold(name: string, source: string): string[] {
  return [...source.matchAll(CONFIRM_TAG)]
    .filter((match) => !HOLD_BINDING.test(match[1]))
    .map((match) => `${name}:${source.slice(0, match.index).split('\n').length}`);
}
```

Its doc comment must not contain the literal tag opener (write
"sb-confirm-dialog tag"), or the gate counts this file.

- [ ] **Step 6: Add the attribute at the five sites, then sweep**

Per the Values table. Then:

```bash
git grep -n "<sb-confirm-dialog" -- 'frontend/src/app/*.ts' | wc -l
wc -l < logs/v254/confirm-sites.txt
git grep -n -A12 "<sb-confirm-dialog" -- frontend/src/app/ui/controls.spec.ts frontend/src/app/ui/hint.spec.ts frontend/src/app/ui/page.spec.ts | grep -c "requireHold"
```
Expected: the production count (non-spec lines of the first command's
output) equals the census's 17 rows (if `logs/v254/` was cleaned, re-run
`python scripts/dev/v254_start_gate.py`); every spec fixture in the three
files binds `requireHold` (one hit per fixture; add any V254-4 missed in
`controls.spec.ts`).

- [ ] **Step 7: Run every confirm-bearing spec and the build**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/testing/confirm.spec.ts --include src/app/ui/confirm-usage.spec.ts \
  --include src/app/ui/controls.spec.ts --include src/app/ui/hint.spec.ts --include src/app/ui/page.spec.ts \
  --include src/app/ui/title-usage.spec.ts \
  --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/workspaces/trades/trades.spec.ts \
  --include src/app/workspaces/trades/trade-detail.spec.ts \
  --include src/app/workspaces/system/system.spec.ts --include src/app/workspaces/system/users-tab.spec.ts \
  --include src/app/workspaces/system/scan-tab.spec.ts --include src/app/workspaces/risk/risk.spec.ts \
  --include src/app/workspaces/analytics/tabs/tuning.spec.ts --include src/app/workspaces/watchlist/watchlist.spec.ts \
  --include src/app/workspaces/gallery/gallery.spec.ts
npm --prefix frontend run build > logs/v254/build-7.txt 2>&1; echo "build exit $?"
grep -n "requireHold\|NG0950\|ERROR" logs/v254/build-7.txt
```
Expected: PASS; build exit 0; no `requireHold` or `ERROR` line (the
transient from V254-4 is over). A remaining NG0950 names a site this census
missed: stop and report it, do not guess its value.

- [ ] **Step 8: Check the gate bites**

Temporarily delete `[requireHold]="true"` from `trades.ts`'s force-reset tag,
run `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/confirm-usage.spec.ts`
and confirm it fails naming `app/workspaces/trades/trades.ts:<line>`; restore
the line and re-run to PASS. Record "gate bite checked" in the commit body.

- [ ] **Step 9: Commit**

```bash
git add frontend/src/app/workspaces/dashboard/dashboard.ts frontend/src/app/workspaces/dashboard/dashboard.spec.ts \
  frontend/src/app/workspaces/trades/trades.ts frontend/src/app/workspaces/trades/trades.spec.ts \
  frontend/src/app/workspaces/trades/trade-detail.ts frontend/src/app/workspaces/trades/trade-detail.spec.ts
git commit -m "feat(ui): requireHold at the close-all, trade, bulk-clear and force-reset confirms (V254-7)"
git add frontend/src/app/ui/hint.spec.ts frontend/src/app/ui/page.spec.ts frontend/src/app/ui/testing/confirm.ts \
  frontend/src/app/ui/testing/confirm.spec.ts frontend/src/app/ui/confirm-usage.spec.ts
git commit -m "test(ui): source gate -- every sb-confirm-dialog binds requireHold; fixtures bind it (V254-7)"
```
Add `ui/controls.spec.ts` to the second commit only if Step 6 changed it.

