# v254 Part 3 — Toasts: kinds and timings, the host UI, the attention bridge

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v254-modals-drawers-and-toasts-design.md](../specs/2026-11-26-v254-modals-drawers-and-toasts-design.md) (§4)
**Index:** [2026-11-26-v254-modals-drawers-and-toasts_0-index.md](2026-11-26-v254-modals-drawers-and-toasts_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Review Focus`, `## Parallelisation`, the task ledger and the `## Handoff` decisions (1, 15, 16, 17 above all) bind every task below.

Tasks V254-8..V254-10. Run strictly in id order, after V254-7 (the branch
builds again from there) and before V254-11 (which edits `ui/layout.ts`
after V254-9's touch-handler change). Every frontend path is the
**post-v252/v253** form: `shell/toast-host.ts` keeps its inline template and
reads its styles from `shell/toast-host.component.scss` (v252); specs read
compiled CSS through `componentCss('app/shell/toast-host.ts')` (path relative
to `frontend/src/`); `MotionService` exposes `animate(): boolean` only and
`provideMotion(true | false | 'live')` (V253-4); `AttentionService`
(`ui/attention/attention.service.ts`) has `announce(cue)` with its
`announced` set and `ANNOUNCE_CLEAR_MS` (V253-13). Line numbers quoted from
`main` shift after v252/v253: find code by its text.

Frontend specs run with
`node frontend/scripts/ng-test.mjs frontend --include <spec>` (path relative to
`frontend/`). No task runs the full suite or the whole frontend run; CI does.

Test conventions below: fake timers as
`vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'Date'] })` (the
service measures the time left with `Date.now()`), `vi.useRealTimers()` in
`afterEach`. jsdom has no reliable `PointerEvent` or `TouchEvent`
constructor, so pointer events are `new MouseEvent(type)` with `pointerType`
defined on them and touch events are `new Event(type, { bubbles: true })`
with `touches` defined — the pattern `ui/layout.spec.ts`'s swipe describe
already uses.

# Phase 3 — Toasts

### Task V254-8: Toast service: kinds, timings, target, pause/resume, stack

**Model:** sonnet — one root service's timer state with every branch pinned by the tests below; no UI, no cross-module design.

**Files:**
- Modify: `frontend/src/app/shell/toast.service.ts`
- Create: `frontend/src/app/shell/toast.service.spec.ts`
- Modify: `frontend/src/app/auth/forbidden.interceptor.spec.ts` (its burst test waits the old 4000ms; `warn` is now 8000 — Handoff 15)

**Interfaces:**
- Consumes: nothing new (Angular `signal`, `computed`).
- Produces (ledger), all exported from `shell/toast.service.ts`:
  - `type AttentionToastKind = 'alert' | 'fill' | 'target' | 'stop' | 'gap' | 'expired'`
  - `type ToastKind = 'info' | 'warn' | 'error' | AttentionToastKind`
  - `interface ToastTarget { kind: 'trade'; id: string }`
  - `interface Toast { id: number; kind: ToastKind; message: string; target: ToastTarget | null; ms: number | null; paused: boolean }`
  - `TOAST_MS: Readonly<Record<ToastKind, number | null>>`, `TOAST_VISIBLE = 4`, `TOAST_TOUCH_RESUME_MS = 2000`
  - `isAttentionKind(kind: ToastKind): kind is AttentionToastKind`
  - `ToastService`: `show(message: string, kind?: ToastKind, ms?: number, target?: ToastTarget): number`; `dismiss(id: number): void`; `pause(id: number): void`; `resume(id: number, delayMs?: number): void`; `toasts: Signal<Toast[]>` (kept: arrival order, every toast — `dashboard.spec.ts` reads `.at(-1)`, the forbidden interceptor dedupes on it); `visible: Signal<Toast[]>` (newest first; the first `TOAST_VISIBLE`, or all while `expanded()`); `hiddenCount: Signal<number>`; `expanded: WritableSignal<boolean>`

Why: spec §4 and Handoff 15. Today every non-error toast lives 4000ms and
the service knows nothing of attention kinds, targets, pausing or a stack.
This task is the model; V254-9 renders it, V254-10 feeds it.

Rules to build:

| Rule | Value |
|---|---|
| Default time per kind | `info` 8000, `warn` 8000, `alert`/`fill`/`expired` 12000, `target`/`stop`/`gap` 15000, `error` `null` |
| `error` | always persists (`ms: null`), even when the caller passes `ms` |
| Explicit `ms` | overrides the kind's default for every non-error kind |
| `target` | stored as given, `null` when omitted |
| `pause(id)` | cancels a pending delayed resume; if the toast is counting, stops its timer and keeps the time left (`remaining - (Date.now() - startedAt)`, floored at 0); sets `paused: true` |
| `resume(id, delayMs = 0)` | only for a paused toast; `delayMs > 0` schedules the resume and leaves `paused: true` until it fires; the resume restarts the timer with the time left and sets `paused: false` |
| No-ops | `pause`/`resume` on an error, an unknown id or a dismissed toast change nothing and throw nothing |
| Stack | `visible` newest first, at most `TOAST_VISIBLE` unless `expanded()`; `hiddenCount = toasts().length - visible().length` |
| Collapse | `dismiss` sets `expanded` false once `TOAST_VISIBLE` or fewer remain |
| Hidden toasts | keep counting down like the visible ones (the row cue persists, spec §4) |

Every toast's clock lives in a private `Map<number, Clock>` with
`interface Clock { timer?: ReturnType<typeof setTimeout>; resumeTimer?: ReturnType<typeof setTimeout>; remaining: number; startedAt: number }`;
`dismiss` clears both timers and deletes the entry. Updating one toast's
`paused` replaces that toast object (`items.update(list => list.map(…))`) so
`visible` and the host re-render.

- [ ] **Step 1: Write the failing service spec**

`frontend/src/app/shell/toast.service.spec.ts`:

```ts
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  TOAST_MS, TOAST_TOUCH_RESUME_MS, TOAST_VISIBLE, ToastKind, ToastService, isAttentionKind,
} from './toast.service';

describe('ToastService (spec v254 §4)', () => {
  let toasts: ToastService;
  const ids = () => toasts.visible().map((t) => t.id);
  const present = (id: number) => toasts.toasts().some((t) => t.id === id);

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'Date'] });
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    toasts = TestBed.inject(ToastService);
  });
  afterEach(() => vi.useRealTimers());

  it('times every kind (info 8s, warn 8s, attention 12s or 15s, error persists)', () => {
    expect(TOAST_MS).toEqual({
      info: 8000, warn: 8000, error: null,
      alert: 12000, fill: 12000, expired: 12000,
      target: 15000, stop: 15000, gap: 15000,
    });
    expect([TOAST_VISIBLE, TOAST_TOUCH_RESUME_MS]).toEqual([4, 2000]);
  });

  it.each(['info', 'warn', 'alert', 'fill', 'target', 'stop', 'gap', 'expired'] as ToastKind[])(
    'dismisses a %s toast after its own time, not before',
    (kind) => {
      const id = toasts.show('m', kind);
      expect(toasts.toasts().find((t) => t.id === id)?.ms).toBe(TOAST_MS[kind]);
      vi.advanceTimersByTime(TOAST_MS[kind]! - 1);
      expect(present(id)).toBe(true);
      vi.advanceTimersByTime(1);
      expect(present(id)).toBe(false);
    },
  );

  it('keeps an error until dismissed, even when a time is passed', () => {
    const id = toasts.show('Could not close trade', 'error', 3000);
    expect(toasts.toasts()[0]).toMatchObject({ kind: 'error', ms: null, paused: false, target: null });
    vi.advanceTimersByTime(60_000);
    expect(present(id)).toBe(true);
    toasts.dismiss(id);
    expect(toasts.toasts()).toEqual([]);
  });

  it('lets an explicit time override the default and defaults the kind to info', () => {
    const id = toasts.show('Saved', undefined, 4000);
    expect(toasts.toasts()[0]).toMatchObject({ kind: 'info', ms: 4000 });
    vi.advanceTimersByTime(4000);
    expect(present(id)).toBe(false);
  });

  it('carries a target, and null without one', () => {
    toasts.show('AAPL stop hit', 'stop', undefined, { kind: 'trade', id: 'p1' });
    toasts.show('Saved');
    expect(toasts.toasts().map((t) => t.target)).toEqual([{ kind: 'trade', id: 'p1' }, null]);
  });

  it('pauses the clock and resumes with only the time left', () => {
    const id = toasts.show('m', 'info');
    vi.advanceTimersByTime(7000);
    toasts.pause(id);
    expect(toasts.toasts()[0].paused).toBe(true);
    vi.advanceTimersByTime(30_000);
    expect(present(id)).toBe(true);
    toasts.resume(id);
    expect(toasts.toasts()[0].paused).toBe(false);
    vi.advanceTimersByTime(999);
    expect(present(id)).toBe(true);
    vi.advanceTimersByTime(1);
    expect(present(id)).toBe(false);
  });

  it('waits out a delayed resume, and a new pause cancels the pending one', () => {
    const id = toasts.show('m', 'info');
    vi.advanceTimersByTime(6000);
    toasts.pause(id);
    toasts.resume(id, TOAST_TOUCH_RESUME_MS);
    vi.advanceTimersByTime(TOAST_TOUCH_RESUME_MS - 1);
    expect(toasts.toasts()[0].paused).toBe(true);
    toasts.pause(id);
    vi.advanceTimersByTime(10_000);
    expect(toasts.toasts()[0].paused).toBe(true);
    toasts.resume(id, TOAST_TOUCH_RESUME_MS);
    vi.advanceTimersByTime(TOAST_TOUCH_RESUME_MS);
    expect(toasts.toasts()[0].paused).toBe(false);
    vi.advanceTimersByTime(1999);
    expect(present(id)).toBe(true);
    vi.advanceTimersByTime(1);
    expect(present(id)).toBe(false);
  });

  it('ignores pause and resume for an error, an unknown id and a dismissed toast', () => {
    const error = toasts.show('boom', 'error');
    const gone = toasts.show('m');
    toasts.dismiss(gone);
    for (const id of [error, gone, 999]) {
      expect(() => { toasts.pause(id); toasts.resume(id); toasts.resume(id, 2000); }).not.toThrow();
    }
    expect(toasts.toasts()).toEqual([expect.objectContaining({ id: error, paused: false })]);
    vi.advanceTimersByTime(60_000);
    expect(present(error)).toBe(true);
  });

  it('stacks newest first: four visible, the rest counted, the next revealed on dismiss', () => {
    for (let i = 1; i <= 10; i++) toasts.show(`t${i}`, 'stop');
    expect(ids()).toEqual([10, 9, 8, 7]);
    expect(toasts.hiddenCount()).toBe(6);
    toasts.dismiss(10);
    expect(ids()).toEqual([9, 8, 7, 6]);
    expect(toasts.hiddenCount()).toBe(5);
  });

  it('shows everything while expanded and collapses once four or fewer remain', () => {
    for (let i = 1; i <= 6; i++) toasts.show(`t${i}`, 'error');
    toasts.expanded.set(true);
    expect(ids()).toEqual([6, 5, 4, 3, 2, 1]);
    expect(toasts.hiddenCount()).toBe(0);
    toasts.dismiss(6);
    expect(toasts.expanded()).toBe(true);
    toasts.dismiss(5);
    expect(toasts.expanded()).toBe(false);
    expect(ids()).toEqual([4, 3, 2, 1]);
  });

  it('keeps toasts() in arrival order, which callers read with .at(-1)', () => {
    toasts.show('first');
    toasts.show('second', 'warn');
    expect(toasts.toasts().map((t) => t.message)).toEqual(['first', 'second']);
  });

  it('tells the attention kinds from the command kinds', () => {
    expect((Object.keys(TOAST_MS) as ToastKind[]).filter(isAttentionKind))
      .toEqual(['alert', 'fill', 'expired', 'target', 'stop', 'gap']);
  });
});
```

(The last case lists the kinds in `TOAST_MS`'s key order — write the record
in the order the first case shows.) The ids are 1..n because each test gets a
fresh `TestBed` and so a fresh root `ToastService`.

- [ ] **Step 2: Run the spec to verify it fails**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/toast.service.spec.ts`
Expected: FAIL — `TOAST_MS`, `isAttentionKind`, `pause`, `visible` are not exported or defined.

- [ ] **Step 3: Implement the service**

`frontend/src/app/shell/toast.service.ts`: keep the class doc comment and the
"errors stay until dismissed" comment; add the exports from Interfaces.
`TOAST_MS` is written in the key order of Step 1's first case;
`isAttentionKind` reads a module `ReadonlySet<ToastKind>` of the six
attention kinds. The class's state and `show`:

```ts
  private next = 1;
  private readonly items = signal<Toast[]>([]);
  private readonly clocks = new Map<number, Clock>();
  private readonly newestFirst = computed(() => [...this.items()].reverse());

  /** Arrival order, every toast (kept from v195: callers read .at(-1)). */
  readonly toasts = this.items.asReadonly();
  /** `+N more` opens the whole stack; collapses on its own at TOAST_VISIBLE. */
  readonly expanded = signal(false);
  readonly visible = computed(() =>
    this.expanded() ? this.newestFirst() : this.newestFirst().slice(0, TOAST_VISIBLE));
  readonly hiddenCount = computed(() => this.items().length - this.visible().length);

  show(message: string, kind: ToastKind = 'info', ms?: number, target?: ToastTarget): number {
    const id = this.next++;
    const duration = kind === 'error' ? null : (ms ?? TOAST_MS[kind]);
    this.items.update((list) => [...list, { id, kind, message, target: target ?? null, ms: duration, paused: false }]);
    if (duration !== null) this.run(id, duration);
    return id;
  }
```

`dismiss(id)`, `pause(id)`, `resume(id, delayMs = 0)` follow the rules table;
private helpers `run(id, ms)` (sets `remaining = ms`, `startedAt = Date.now()`,
`timer = setTimeout(() => this.dismiss(id), ms)`, creating the clock entry on
first use) and `setPaused(id, paused)`. An error toast has no clock entry,
which is what makes `pause`/`resume` no-ops for it. Every method stays a few
lines (complexity well under 15).

- [ ] **Step 4: Fix the interceptor spec for the new `warn` time**

`frontend/src/app/auth/forbidden.interceptor.spec.ts`, test
`'shows one toast for a burst, and toasts again once it has gone'`: replace
`vi.advanceTimersByTime(4000);` with `vi.advanceTimersByTime(TOAST_MS.warn!);`
and add `TOAST_MS` to its `../shell/toast.service` import. No other line changes.

- [ ] **Step 5: Run the specs to verify they pass**

Run:
```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/shell/toast.service.spec.ts \
  --include src/app/auth/forbidden.interceptor.spec.ts --include src/app/shell/toast-host.spec.ts \
  --include src/app/workspaces/dashboard/dashboard.spec.ts
```
Expected: PASS. `toast-host.spec.ts` still passes untouched (its fake-timer
case passes `ms` 4000 explicitly; the host still reads `toasts()` until
V254-9); `dashboard.spec.ts` reads `toasts().at(-1)`, unchanged.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/shell/toast.service.ts frontend/src/app/shell/toast.service.spec.ts frontend/src/app/auth/forbidden.interceptor.spec.ts
git commit -m "feat(ui): toast kinds with per-kind timing, targets, pause and resume, four-visible stack (V254-8)"
```

### Task V254-9: Toast host: icon and label, ✕, `+N more`, phone top, roles

**Model:** sonnet — one component's template and CSS against a fixed service contract plus a one-signal root service; the tests pin every branch.

**Files:**
- Modify: `frontend/src/app/shell/toast-host.ts` (template, `TOAST_META`, `toastTargetLink`, `open`, `dismiss`, `roleOf`)
- Modify (v252 creates it): `frontend/src/app/shell/toast-host.component.scss`
- Modify: `frontend/src/app/shell/toast-host.spec.ts`
- Modify: `frontend/src/app/ui/elevation.spec.ts` (the toast pin: `<button` → `<div`)
- Modify: `frontend/src/app/ui/contrast.spec.ts` (edge colours ≥3:1)
- Create: `frontend/src/app/ui/overlay-state.ts`, `frontend/src/app/ui/overlay-state.spec.ts`
- Modify: `frontend/src/app/ui/layout.ts` (Drawer touch handlers set `sheetDragging`), `frontend/src/app/ui/layout.spec.ts` (two small cases in the swipe describe)

**Interfaces:**
- Consumes: V254-8 `ToastService` (`visible`, `hiddenCount`, `expanded`, `dismiss`), `Toast`, `ToastKind`, `ToastTarget`, `isAttentionKind`; `Icon` (`sb-icon`, inputs `name`, `title`) and `IconName`/`ICON_NAMES` from `ui/icon.ts`; v253 `provideMotion`; v252 `componentCss`; V252-16 token `--space-12`.
- Produces (ledger):
  - `TOAST_META: Readonly<Record<ToastKind, { icon: IconName; label: string; edge: string }>>` (edge = CSS custom property name) and `toastTargetLink(target: ToastTarget): { commands: unknown[]; queryParams: Record<string, string> }`, exported from `shell/toast-host.ts`
  - `OverlayStateService { sheetDragging: WritableSignal<boolean> }` (`ui/overlay-state.ts`, `providedIn: 'root'`)
  - DOM for V254-9b and V254-18: `div.toast.elev-overlay.<kind>` (one per visible toast), `button.toast-body`, `.toast-label`, `.toast-message`, `button.toast-dismiss[aria-label=Dismiss]`, `button.toast-more`; `.host.dragging` while a sheet drags
  - host method `dismiss(id: number): void` (V254-9b extends it to drop the toast's holds)
- Left to V254-9b: hover/focus/touch pause, swipe, `TOAST_SWIPE_PX`, the countdown bar.

Why: spec §4, Handoff 16 and 17. A toast must say what happened without
colour (icon + label), take you to the trade, be dismissable by ✕, and not
flood the screen. Attention kinds stay silent: v253's live region already
spoke them.

Decisions fixed here:

| Kind | `icon` (existing `IconName`) | `label` | `edge` |
|---|---|---|---|
| `info` | `info` | Info | `--text-muted` |
| `warn` | `risk` | Warning | `--warn` |
| `error` | `system` | Error | `--neg` |
| `alert` | `pending` | New alert | `--accent` |
| `fill` | `opened` | Filled | `--pos` |
| `target` | `partial` | Target hit | `--pos` |
| `stop` | `closed` | Stop hit | `--neg` |
| `gap` | `down` | Gap | `--neg` |
| `expired` | `cancelled` | Expired | `--text-muted` |

Nine distinct icons, all already in `ICON_NAMES` (none added). Role: `alert`
for `error`, `status` for `info`/`warn`, none for attention kinds; the outer
`role="status" aria-live="polite"` on `.host` goes. `toastTargetLink` →
`{ commands: ['/dashboard'], queryParams: { trade: target.id } }` (the
dashboard's `?trade=` cold open). `open(toast)`: `dismiss(toast.id)`, then,
with a target, `router.navigate(link.commands, { queryParams: link.queryParams })`.

- [ ] **Step 1: Write the failing host spec**

`frontend/src/app/shell/toast-host.spec.ts`: keep the
`'enters with sb-pop-in and leaves with sb-fade-out …'` test as v252/v253 left
it, changing only its template regex to `/<div class="toast elev-overlay"[^>]*>/`.
Replace every other test with the block below (imports: add `Router`,
`provideRouter` from `@angular/router`, `provideMotion` from
`../ui/motion/motion.service`, `componentCss` from
`../ui/testing/component-css`, `ICON_NAMES` from `../ui/icon`, and
`TOAST_META`, `toastTargetLink` from `./toast-host`):

```ts
describe('ToastHost (spec v254 §4)', () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  function mount(motion = false) {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), provideRouter([]), provideMotion(motion)] });
    const fixture = TestBed.createComponent(ToastHost);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const shown = () => [...el.querySelectorAll<HTMLElement>('.toast')];
    const text = (sel: string) => shown().map((t) => t.querySelector(sel)!.textContent!.trim());
    /** Leave animations are skipped in TestBed; whenStable lets the removal land (old spec's pattern). */
    const render = async () => {
      fixture.detectChanges();
      await fixture.whenStable();
      fixture.detectChanges();
    };
    return { fixture, el, shown, text, toasts: TestBed.inject(ToastService), render };
  }

  it('names every kind with a distinct existing icon, a label and an edge token', () => {
    const icons = Object.values(TOAST_META).map((m) => m.icon);
    expect(new Set(icons).size).toBe(9);
    for (const icon of icons) expect(ICON_NAMES).toContain(icon);
    expect(Object.fromEntries(Object.entries(TOAST_META).map(([k, m]) => [k, [m.label, m.edge]]))).toEqual({
      info: ['Info', '--text-muted'], warn: ['Warning', '--warn'], error: ['Error', '--neg'],
      alert: ['New alert', '--accent'], fill: ['Filled', '--pos'], target: ['Target hit', '--pos'],
      stop: ['Stop hit', '--neg'], gap: ['Gap', '--neg'], expired: ['Expired', '--text-muted'],
    });
  });

  it('renders icon, label, message and a ✕ per toast, newest first', async () => {
    const { shown, text, toasts, render } = mount();
    toasts.show('Scan triggered');
    toasts.show('Could not close trade', 'error');
    await render();
    expect(text('.toast-message')).toEqual(['Could not close trade', 'Scan triggered']);
    expect(text('.toast-label')).toEqual(['Error', 'Info']);
    expect(shown()[0].classList).toContain('elev-overlay');
    expect(shown()[0].classList).toContain('error');
    expect(shown()[0].querySelector('sb-icon')!.getAttribute('title')).toBe('Error');
    expect(shown()[0].querySelector('button.toast-dismiss')!.getAttribute('aria-label')).toBe('Dismiss');
  });

  it('gives command toasts a role, attention kinds none, and the host no live region', async () => {
    const { el, shown, toasts, render } = mount();
    toasts.show('i');
    toasts.show('w', 'warn');
    toasts.show('e', 'error');
    toasts.show('NVDA stop hit, −1.0R', 'stop');
    await render();
    expect(shown().map((t) => t.getAttribute('role'))).toEqual([null, 'alert', 'status', 'status']);
    expect(el.querySelectorAll('[aria-live]').length).toBe(0);
    expect(el.querySelector('.host')!.hasAttribute('role')).toBe(false);
  });

  it('opens the target from the body and dismisses; without a target the body only dismisses', async () => {
    const { shown, text, toasts, render } = mount();
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    expect(toastTargetLink({ kind: 'trade', id: 'p1' })).toEqual({ commands: ['/dashboard'], queryParams: { trade: 'p1' } });
    toasts.show('Saved');
    toasts.show('AAPL stop hit', 'stop', undefined, { kind: 'trade', id: 'p1' });
    await render();
    shown()[0].querySelector<HTMLButtonElement>('button.toast-body')!.click();
    await render();
    expect(navigate).toHaveBeenCalledWith(['/dashboard'], { queryParams: { trade: 'p1' } });
    expect(text('.toast-message')).toEqual(['Saved']);
    shown()[0].querySelector<HTMLButtonElement>('button.toast-body')!.click();
    await render();
    expect(navigate).toHaveBeenCalledTimes(1);
    expect(shown()).toEqual([]);
  });

  it('dismisses from the ✕ without opening the target', async () => {
    const { shown, toasts, render } = mount();
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    toasts.show('AAPL stop hit', 'stop', undefined, { kind: 'trade', id: 'p1' });
    await render();
    shown()[0].querySelector<HTMLButtonElement>('button.toast-dismiss')!.click();
    await render();
    expect(shown()).toEqual([]);
    expect(navigate).not.toHaveBeenCalled();
  });

  it('keeps an error on screen until its ✕ is pressed', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'Date'] });
    const { shown, text, toasts, render } = mount();
    toasts.show('Saved', 'info', 4000);
    toasts.show('Could not close trade', 'error');
    vi.advanceTimersByTime(60_000);
    vi.useRealTimers();
    await render();
    expect(text('.toast-message')).toEqual(['Could not close trade']);
    shown()[0].querySelector<HTMLButtonElement>('button.toast-dismiss')!.click();
    await render();
    expect(shown()).toEqual([]);
  });

  it('stacks a burst of ten as four plus +6 more', async () => {
    const { el, shown, text, toasts, render } = mount();
    for (let i = 1; i <= 10; i++) toasts.show(`t${i}`, 'stop');
    await render();
    const more = () => el.querySelector<HTMLButtonElement>('button.toast-more');
    expect(text('.toast-message')).toEqual(['t10', 't9', 't8', 't7']);
    expect(more()!.textContent!.trim()).toBe('+6 more');
    expect(more()!.tabIndex).toBe(0);
    shown()[0].querySelector<HTMLButtonElement>('button.toast-dismiss')!.click();
    await render();
    expect(text('.toast-message')).toEqual(['t9', 't8', 't7', 't6']);
    expect(more()!.textContent!.trim()).toBe('+5 more');
    more()!.click();
    await render();
    expect(shown().length).toBe(9);
    expect(more()).toBeNull();
  });

  it('hides the stack while a bottom sheet is dragged', async () => {
    const { el, toasts, render } = mount();
    toasts.show('Saved');
    await render();
    TestBed.inject(OverlayStateService).sheetDragging.set(true);
    await render();
    expect(el.querySelector('.host')!.classList).toContain('dragging');
  });

  it('sits bottom-right from 640, at the top under the safe area on a phone, hidden while a sheet drags', () => {
    const css = componentCss('app/shell/toast-host.ts').replace(/\s+/g, ' ');
    expect(css).toMatch(/\.host \{[^}]*right: var\(--space-20\);[^}]*bottom: var\(--space-20\)/);
    const phone = css.slice(css.indexOf('@media (max-width: 639px)'));
    expect(phone).toMatch(/\.host \{[^}]*top: calc\(env\(safe-area-inset-top\) \+ var\(--space-12\)\)/);
    expect(phone).toMatch(/\.host \{[^}]*left: var\(--space-12\);[^}]*right: var\(--space-12\);[^}]*bottom: auto/);
    expect(css).toMatch(/\.host\.dragging \{[^}]*visibility: hidden/);
    expect(css).toMatch(/\.toast-dismiss \{[^}]*min-width: var\(--control-h\);[^}]*min-height: var\(--control-h\)/);
    for (const [kind, meta] of Object.entries(TOAST_META)) {
      expect(css, kind).toMatch(new RegExp(`\\.toast\\.${kind} \\{[^}]*border-left-color: var\\(${meta.edge}\\)`));
    }
  });
});
```

(also import `OverlayStateService` from `../ui/overlay-state`). `--space-12`
comes from V252-16 (spec gutter 12px); if v252 shipped it under another
name, use that token and adjust the two regexes. Keep the property order
the regexes expect (`right` before `bottom`; `left`, `right`, `bottom`).

- [ ] **Step 2: Write the failing overlay-state, layout, elevation and contrast cases**

`frontend/src/app/ui/overlay-state.spec.ts`:

```ts
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { OverlayStateService } from './overlay-state';

describe('OverlayStateService (spec v254 §4)', () => {
  it('starts with no sheet dragging and is one root instance', () => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const state = TestBed.inject(OverlayStateService);
    expect(state.sheetDragging()).toBe(false);
    state.sheetDragging.set(true);
    expect(TestBed.inject(OverlayStateService).sheetDragging()).toBe(true);
  });
});
```

`frontend/src/app/ui/layout.spec.ts`, inside
`describe('sb-drawer swipe down to close (phone sheet)')` (reuse its `setup`
and `touch`; import `OverlayStateService` from `./overlay-state`):

```ts
  it('flags the sheet drag for the toast host while the finger pulls', () => {
    const { body } = setup(true);
    const state = TestBed.inject(OverlayStateService);
    touch('touchstart', 100, body); touch('touchmove', 130, body);
    expect(state.sheetDragging()).toBe(true);
    touch('touchend', 130, body);
    expect(state.sheetDragging()).toBe(false);
  });

  it('never flags a drag off the phone', () => {
    const { body } = setup(false);
    touch('touchstart', 100, body); touch('touchmove', 300, body);
    expect(TestBed.inject(OverlayStateService).sheetDragging()).toBe(false);
  });
```

`frontend/src/app/ui/elevation.spec.ts`: in `'puts the confirm dialog, the
drawer and every toast on .elev-overlay'` replace
`'<button class="toast elev-overlay"'` with `'<div class="toast elev-overlay"'`.
The `.toast` rule must keep no `background`/`box-shadow` (unchanged case).

`frontend/src/app/ui/contrast.spec.ts`: import `TOAST_META` from
`../shell/toast-host` and append after the theme loop:

```ts
/** v254 §4: a toast's edge is its type's colour cue; it must read at 3:1 on the overlay. */
for (const theme of TOKEN_THEMES) {
  describe(`v254: toast edges on --surface-overlay (${theme})`, () => {
    for (const [kind, meta] of Object.entries(TOAST_META)) {
      it(`${kind} (${meta.edge}) clears 3:1`, () => {
        expect(ratio(resolveTokenIn(theme, meta.edge), resolveTokenIn(theme, '--surface-overlay'))).toBeGreaterThanOrEqual(3);
      });
    }
  });
}
```

Every edge is already a text token (≥4.5:1 by the gates above), so this
passes on today's palette; if one fails, swap it for the next semantic token
that passes and record the swap in the spec's `## Results` (Handoff 16).

- [ ] **Step 3: Run the specs to verify they fail**

Run:
```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/shell/toast-host.spec.ts --include src/app/ui/overlay-state.spec.ts \
  --include src/app/ui/layout.spec.ts --include src/app/ui/elevation.spec.ts --include src/app/ui/contrast.spec.ts
```
Expected: FAIL — `TOAST_META`, `./overlay-state` missing; `.toast-message`, `<div class="toast` absent.

- [ ] **Step 4: Implement `OverlayStateService` and the Drawer flag**

`frontend/src/app/ui/overlay-state.ts`: `@Injectable({ providedIn: 'root' }) export class OverlayStateService { readonly sheetDragging = signal(false); }`
with a doc comment (the phone sheet sets it; the toast host hides while true).

`frontend/src/app/ui/layout.ts`, class `Drawer`: `private readonly overlay = inject(OverlayStateService);`.
In `onTouchMove`: in the `bodyScrolled` branch set `sheetDragging` false
before `return`; after `this.swipe.dy = …` set
`this.overlay.sheetDragging.set(this.swipe.dy > 0)`. In `onTouchEnd`, first
line: `this.overlay.sheetDragging.set(false)`. In the constructor:
`inject(DestroyRef).onDestroy(() => this.overlay.sheetDragging.set(false));`
(a sheet destroyed mid-drag must not hide toasts for good). Nothing else in
the Drawer changes; the existing swipe and geometry tests stay as they are.

- [ ] **Step 5: Implement the host**

`frontend/src/app/shell/toast-host.ts`: `imports: [Icon]`; the exports and
decisions above. Class members: `toasts = inject(ToastService)`,
`overlay = inject(OverlayStateService)`, `router = inject(Router)`,
`META = TOAST_META`, `roleOf(kind: ToastKind): 'alert' | 'status' | null`,
`open(toast: Toast)`, `dismiss(id: number)` (calls `toasts.dismiss(id)`).
Template (keep the v168 comment about the enter/leave classes above the
toast `div`):

```html
<div class="host" [class.dragging]="overlay.sheetDragging()">
  @for (toast of toasts.visible(); track toast.id) {
    @let meta = META[toast.kind];
    <div class="toast elev-overlay" [class]="toast.kind" [attr.role]="roleOf(toast.kind)"
         animate.enter="sb-pop-in" animate.leave="sb-fade-out">
      <button type="button" class="toast-body" (click)="open(toast)">
        <sb-icon [name]="meta.icon" [title]="meta.label" />
        <span class="toast-label">{{ meta.label }}</span>
        <span class="toast-message">{{ toast.message }}</span>
      </button>
      <button type="button" class="toast-dismiss" aria-label="Dismiss" (click)="dismiss(toast.id)">
        <sb-icon name="close" title="Dismiss" />
      </button>
    </div>
  }
  @if (toasts.hiddenCount() > 0) {
    <button type="button" class="toast-more elev-overlay" (click)="toasts.expanded.set(true)">+{{ toasts.hiddenCount() }} more</button>
  }
</div>
```

`frontend/src/app/shell/toast-host.component.scss` (`@use 'sb' as *;`, mixins
only): `.host` keeps `position: fixed; right: var(--space-20); bottom: var(--space-20); display: flex; flex-direction: column; gap: var(--space-8); z-index: 10;`
and adds `max-height: calc(100dvh - 2 * var(--space-20)); overflow-y: auto;`;
`.host.dragging { visibility: hidden; }`; `.toast { position: relative; display: flex; align-items: flex-start; max-width: min(360px, calc(100vw - 2 * var(--space-20))); border-left-width: 2px; color: var(--text); font-size: var(--text-table); overflow: hidden; }`
(no background, no shadow: `.elev-overlay` paints them); `.toast-body`
(`flex: 1; display: grid; grid-template-columns: auto 1fr; gap: var(--space-4) var(--space-8); padding: var(--space-8) var(--space-14); background: none; border: 0; color: inherit; font: inherit; text-align: left; cursor: pointer;`),
`.toast-message { grid-column: 1 / -1; }`, `.toast-label { font-weight: 600; }`;
`.toast-dismiss { min-width: var(--control-h); min-height: var(--control-h); background: none; border: 0; color: var(--text-muted); cursor: pointer; }`
(`--control-h` is 44px on touch); one `.toast.<kind> { border-left-color: var(<edge>); }`
per `TOAST_META` row; `.toast-body:focus-visible, .toast-dismiss:focus-visible, .toast-more:focus-visible { @include focus-ring; }`;
`.toast-more { align-self: flex-end; min-height: var(--control-h); padding: 0 var(--space-14); color: var(--text); font: inherit; cursor: pointer; }`;
`@include phone { .host { top: calc(env(safe-area-inset-top) + var(--space-12)); left: var(--space-12); right: var(--space-12); bottom: auto; } .toast { max-width: none; } .toast-more { align-self: stretch; } }`.
Stay under the 5kB `anyComponentStyle` warn budget.

- [ ] **Step 6: Run the specs to verify they pass**

Run the Step 3 command, then the shell spec that mounts the host:
`node frontend/scripts/ng-test.mjs frontend --include src/app/shell/shell.spec.ts`.
Expected: PASS; the existing drawer swipe and geometry tests unchanged.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/ui/overlay-state.ts frontend/src/app/ui/overlay-state.spec.ts frontend/src/app/ui/layout.ts frontend/src/app/ui/layout.spec.ts
git commit -m "feat(ui): phone sheet publishes its drag so overlays can step aside (V254-9)"
git add frontend/src/app/shell/toast-host.ts frontend/src/app/shell/toast-host.component.scss frontend/src/app/shell/toast-host.spec.ts frontend/src/app/ui/elevation.spec.ts frontend/src/app/ui/contrast.spec.ts
git commit -m "feat(ui): typed toasts with icon, label, dismiss, target link, +N more and phone top placement (V254-9)"
```

### Task V254-9b: Toast host: pause on hover, focus and touch; swipe to dismiss; countdown bar

**Model:** sonnet — gesture handlers and a small animation directive on the V254-9 host, every branch pinned by the tests below.

**Files:**
- Modify: `frontend/src/app/shell/toast-host.ts` (hold bookkeeping, pointer/focus/touch handlers, `TOAST_SWIPE_PX`, `ToastCountdown` directive)
- Modify (v252 creates it): `frontend/src/app/shell/toast-host.component.scss` (`.toast-countdown`)
- Modify: `frontend/src/app/shell/toast-host.spec.ts`

**Interfaces:**
- Consumes: V254-8 `ToastService.pause(id)`, `resume(id, delayMs?)`, `TOAST_TOUCH_RESUME_MS`, `Toast.ms`, `Toast.paused`; V254-9's host (`mount()` spec helper returning `{ fixture, el, shown, text, toasts, render }`, `div.toast`, `button.toast-body`, host `dismiss(id)`); v253 `MotionService.animate()`, `provideMotion`.
- Produces (ledger): `TOAST_SWIPE_PX = 80` (exported from `shell/toast-host.ts`); DOM `span.toast-countdown[aria-hidden=true]` inside each toast with a time (absent for errors).

Why: spec §4 — "the countdown bar pauses on hover, on focus, and while
touched (resuming 2s after release)" and "swipe right dismisses, besides the
✕". Split from V254-9 to keep each task under the size cap.

Rules to build:

- Hold bookkeeping in the host: `private readonly holds = new Map<number, Set<'hover' | 'focus' | 'touch'>>()`.
  `hold(id, reason)` calls `toasts.pause(id)` when the toast's set goes from
  empty to non-empty; `release(id, reason, delayMs = 0)` calls
  `toasts.resume(id, delayMs)` when it empties. The host's `dismiss(id)` now
  deletes `holds[id]` before calling the service.
- Hover: `(pointerenter)`/`(pointerleave)` → `onPointer(event: PointerEvent, id, entering: boolean)`;
  ignored when `event.pointerType === 'touch'` (touch has its own path).
- Focus: `(focusin)` → `hold(id, 'focus')`; `(focusout)` → `onFocusOut(event: FocusEvent, id)`
  releases only when `event.relatedTarget` is not inside `event.currentTarget`.
- Touch and swipe: `onTouchStart(event, id)` holds `'touch'` and records
  `{ id, x: touches[0].clientX, dx: 0, el: currentTarget }`; `onTouchMove(event)`
  sets `dx = max(0, clientX - x)` and `el.style.transform = dx ? 'translateX(<dx>px)' : ''`;
  `onTouchEnd(id)` (also `touchcancel`) dismisses when `dx > TOAST_SWIPE_PX`,
  else clears the transform and releases `'touch'` with `TOAST_TOUCH_RESUME_MS`.
  Right only: a left drag never moves the toast.
- Countdown: a directive, not CSS keyframes (every keyframe lives in
  `_motion.scss`, v253, and the one reduced-motion block must not grow).
  `ToastCountdown` (`[sbToastCountdown]`, same file): `sbToastCountdown = input.required<number>()`,
  `paused = input(false)`. Its constructor's `afterNextRender` creates
  `el.animate([{ transform: 'scaleX(1)' }, { transform: 'scaleX(0)' }], { duration: this.sbToastCountdown(), easing: 'linear', fill: 'forwards' })`
  only when `motion.animate()` and `typeof el.animate === 'function'`, and
  pauses it at once if `paused()`; an `effect` calls `pause()` or `play()` on
  the animation (when one exists) as `paused()` changes; `DestroyRef.onDestroy`
  cancels it. Under reduced motion or without `Element.animate` the bar stays
  full and static. The service's `paused` flips back only when a delayed
  resume really fires, so bar and timer stay in step.

- [ ] **Step 1: Write the failing tests**

`frontend/src/app/shell/toast-host.spec.ts`: add `TOAST_SWIPE_PX` to the
`./toast-host` import, add
`delete (HTMLElement.prototype as Partial<HTMLElement>).animate;` to the
describe's `afterEach`, and append inside `describe('ToastHost (spec v254 §4)')`:

```ts
  const pointer = (type: string, pointerType: string) => {
    const event = new MouseEvent(type);
    Object.defineProperty(event, 'pointerType', { value: pointerType });
    return event;
  };
  const touch = (target: Element, type: string, x: number) => {
    const event = new Event(type, { bubbles: true });
    Object.defineProperty(event, 'touches', { value: type === 'touchend' ? [] : [{ clientX: x, clientY: 0 }] });
    target.dispatchEvent(event);
  };

  it('pauses on hover and on focus, and resumes once both have gone', () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'Date'] });
    const { fixture, shown, toasts } = mount();
    toasts.show('Saved');
    fixture.detectChanges();
    vi.advanceTimersByTime(7000);
    const toast = shown()[0];
    const body = toast.querySelector('button.toast-body')!;
    toast.dispatchEvent(pointer('pointerenter', 'mouse'));
    body.dispatchEvent(new FocusEvent('focusin', { bubbles: true }));
    toast.dispatchEvent(pointer('pointerleave', 'mouse'));
    vi.advanceTimersByTime(30_000);
    expect(toasts.toasts()[0].paused).toBe(true);
    body.dispatchEvent(new FocusEvent('focusout', { bubbles: true, relatedTarget: toast.querySelector('button.toast-dismiss') }));
    expect(toasts.toasts()[0].paused).toBe(true);
    body.dispatchEvent(new FocusEvent('focusout', { bubbles: true, relatedTarget: null }));
    expect(toasts.toasts()[0].paused).toBe(false);
    vi.advanceTimersByTime(1000);
    expect(toasts.toasts()).toEqual([]);
  });

  it('ignores a touch hover; a touch pauses and resumes 2s after release', () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'Date'] });
    const { fixture, shown, toasts } = mount();
    toasts.show('Saved');
    fixture.detectChanges();
    shown()[0].dispatchEvent(pointer('pointerenter', 'touch'));
    expect(toasts.toasts()[0].paused).toBe(false);
    touch(shown()[0], 'touchstart', 10);
    expect(toasts.toasts()[0].paused).toBe(true);
    touch(shown()[0], 'touchend', 10);
    vi.advanceTimersByTime(1999);
    expect(toasts.toasts()[0].paused).toBe(true);
    vi.advanceTimersByTime(1);
    expect(toasts.toasts()[0].paused).toBe(false);
  });

  it('dismisses on a swipe right past 80px and springs back from a short or leftward one', async () => {
    const { shown, toasts, render } = mount();
    toasts.show('Saved');
    await render();
    const toast = shown()[0];
    touch(toast, 'touchstart', 100);
    touch(toast, 'touchmove', 40);
    expect(toast.style.transform).toBe('');
    touch(toast, 'touchmove', 150);
    expect(toast.style.transform).toBe('translateX(50px)');
    touch(toast, 'touchend', 150);
    expect(toast.style.transform).toBe('');
    expect(toasts.toasts().length).toBe(1);
    touch(toast, 'touchstart', 10);
    touch(toast, 'touchmove', 10 + TOAST_SWIPE_PX + 1);
    touch(toast, 'touchend', 0);
    await render();
    expect(toasts.toasts()).toEqual([]);
    expect(shown()).toEqual([]);
  });

  it('runs the countdown over the toast time and pauses it with the toast; none for an error', async () => {
    const anim = { pause: vi.fn(), play: vi.fn(), cancel: vi.fn() };
    const animate = vi.fn(() => anim);
    Object.defineProperty(HTMLElement.prototype, 'animate', { value: animate, configurable: true });
    const { fixture, shown, toasts, render } = mount(true);
    toasts.show('boom', 'error');
    const id = toasts.show('AAPL entry filled', 'fill');
    await render();
    expect(shown()[1].querySelector('.toast-countdown')).toBeNull();
    expect(shown()[0].querySelector('.toast-countdown')!.getAttribute('aria-hidden')).toBe('true');
    expect(animate).toHaveBeenCalledTimes(1);
    expect(animate.mock.calls[0][1]).toMatchObject({ duration: 12000, easing: 'linear', fill: 'forwards' });
    toasts.pause(id);
    fixture.detectChanges();
    expect(anim.pause).toHaveBeenCalled();
    toasts.resume(id);
    fixture.detectChanges();
    expect(anim.play).toHaveBeenCalled();
    toasts.dismiss(id);
    await render();
    expect(anim.cancel).toHaveBeenCalled();
  });

  it('starts no countdown animation under reduced motion, and leaves the bar static', async () => {
    const animate = vi.fn();
    Object.defineProperty(HTMLElement.prototype, 'animate', { value: animate, configurable: true });
    const { shown, toasts, render } = mount(false);
    toasts.show('Saved');
    await render();
    expect(shown()[0].querySelector('.toast-countdown')).not.toBeNull();
    expect(animate).not.toHaveBeenCalled();
  });

  it('draws the countdown as a 2px bar along the bottom edge, shrinking from the left', () => {
    const css = componentCss('app/shell/toast-host.ts').replace(/\s+/g, ' ');
    expect(css).toMatch(/\.toast-countdown \{[^}]*position: absolute;[^}]*bottom: 0;[^}]*height: 2px;[^}]*transform-origin: left/);
    expect(css).not.toContain('@keyframes');
  });
```

- [ ] **Step 2: Run the spec to verify it fails**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/toast-host.spec.ts`
Expected: FAIL — `TOAST_SWIPE_PX` not exported; no pause on hover; no `.toast-countdown`.

- [ ] **Step 3: Implement**

`frontend/src/app/shell/toast-host.ts`: `imports: [Icon, ToastCountdown]`;
`export const TOAST_SWIPE_PX = 80;`; the members from Rules. The toast `div`
gains

```html
(pointerenter)="onPointer($event, toast.id, true)" (pointerleave)="onPointer($event, toast.id, false)"
(focusin)="hold(toast.id, 'focus')" (focusout)="onFocusOut($event, toast.id)"
(touchstart)="onTouchStart($event, toast.id)" (touchmove)="onTouchMove($event)"
(touchend)="onTouchEnd(toast.id)" (touchcancel)="onTouchEnd(toast.id)"
```

and, as its last child,

```html
@if (toast.ms !== null) {
  <span class="toast-countdown" aria-hidden="true" [sbToastCountdown]="toast.ms" [paused]="toast.paused"></span>
}
```

Touch handlers take `event: TouchEvent` and read `event.touches[0].clientX`;
the swipe state is one private field (one finger, one toast at a time).
Each handler is a few lines (complexity well under 15).

`frontend/src/app/shell/toast-host.component.scss`: add
`.toast-countdown { position: absolute; left: 0; right: 0; bottom: 0; height: 2px; background: var(--border-strong); transform-origin: left; }`
(no `transition`, no keyframes).

- [ ] **Step 4: Run the specs to verify they pass**

Run:
```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/shell/toast-host.spec.ts \
  --include src/app/ui/elevation.spec.ts --include src/app/shell/shell.spec.ts
```
Expected: PASS, V254-9's cases unchanged.

- [ ] **Step 5: Check at every width**

Playwright against the dev server (`ng serve`, so Angular's `window.ng`
debug API exists; log in with `.env` credentials loaded inside the script,
never printed or passed on a command line). On `/app/dashboard` raise toasts with
`page.evaluate(() => { const el = document.querySelector('sb-toast-host'); const t = (window as any).ng.getComponent(el).toasts; t.show('Saved'); t.show('Could not close positions.', 'error'); for (let i = 1; i <= 5; i++) t.show('AAPL stop hit, −1.0R', 'stop', undefined, { kind: 'trade', id: 'x' + i }); (window as any).ng.applyChanges(el); })`
and screenshot at 390, 768, 1023, 1024, 1440 and 1920: bottom-right from
640, top with 12px gutters at 390, `+3 more` reachable by Tab, ✕ at least
44px tall at 390 and 768, the countdown bar shrinking and freezing under
the mouse, no sideways scroll. Nothing is committed from this step.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/shell/toast-host.ts frontend/src/app/shell/toast-host.component.scss frontend/src/app/shell/toast-host.spec.ts
git commit -m "feat(ui): toasts pause on hover, focus and touch, swipe right to dismiss, countdown bar (V254-9b)"
```


### Task V254-10: Attention events raise toasts

**Model:** sonnet — a listener hook on one v253 service and a small root bridge with a table-driven kind map; the tests pin every kind and the dedupe.

**Files:**
- Modify (v253 creates it): `frontend/src/app/ui/attention/attention.service.ts` (the `onEvent` hook only; V253-11, V253-13b)
- Modify (v253 creates it): `frontend/src/app/ui/attention/attention.service.spec.ts`
- Create: `frontend/src/app/shell/attention-toasts.ts`, `frontend/src/app/shell/attention-toasts.spec.ts`
- Modify: `frontend/src/app/shell/shell.ts` (start the bridge), `frontend/src/app/shell/shell.spec.ts`

**Interfaces:**
- Consumes: v253 `AttentionService.announce(cue: AttentionCue): void` (its `announced` set, the `!cue.announce || !cue.id` guard), `politeMessage`, `assertiveMessage`, `ATTENTION_STORAGE`; v253 `AttentionKind`, `ATTENTION_KINDS`, `AttentionCue { kind; id; chip; announce: string | null; assertive }` from `ui/attention/attention.ts`; V254-8 `ToastService.show(message, kind?, ms?, target?)`, `toasts`, `visible`, `hiddenCount`, `dismiss`, `TOAST_MS`, `TOAST_VISIBLE`, `AttentionToastKind`, `isAttentionKind`; V254-9 DOM `div.toast.<kind>`, `.toast-message` (no `role` on attention kinds, no outer live region); v253 shell `.att-live` regions and the shell's protected `attention` field.
- Produces (ledger):
  - `AttentionService.onEvent(listener: (cue: AttentionCue) => void): () => void` — the listener runs once per cue, at the moment `announce(cue)` announces it (after the live-region text is set); the return value unsubscribes.
  - `ATTENTION_TOAST_KIND: Readonly<Record<AttentionKind, AttentionToastKind | null>>` and `class AttentionToasts { start(): void }` (`providedIn: 'root'`), exported from `shell/attention-toasts.ts`.

Why: spec §4 ("added: `alert`, `fill`, `target`, `stop`, `gap`, `expired`,
raised by `AttentionService` (v253) whenever it records one of those
events") and Handoff 1, which fixes the contract the v253 ledger lacked.
The hook sits on `announce(cue)` because that is the one place v253 already
decides "this event happened, once per page load". The toast therefore
inherits v253's dedupe for free: a repeat of the same cue, a kind-only cue
(`id === ''`) and a cue with nothing to say (`announce === null`) never
reach the listener. The bridge adds no announcement of its own (V254-9
gives attention-kind toasts no `role`), so a screen reader hears the event
once, from v253's live region.

Rules to build:

- `onEvent` keeps a `Set` of listeners. `announce(cue)` calls them, in
  subscription order over a copy of the set, as its **last** statement,
  after the live-region update and the clear timer, so a listener sees the
  spoken text and an exception in a listener cannot stop the announcement.
  Nothing else in `AttentionService` changes (Global Constraints:
  "`AttentionService` gains only the `onEvent` hook").
- `ATTENTION_TOAST_KIND` is exactly Handoff 1's table: `new`→`alert`,
  `filled`→`fill`, `tp1`/`tp2`→`target`, `stop`→`stop`, `gap`→`gap`,
  `expired`→`expired`, `near`/`stale`→`null`.
- `AttentionToasts.start()` is idempotent (a second call does nothing),
  subscribes through `onEvent`, and unsubscribes when its injector is
  destroyed (`DestroyRef` injected as a field, so `start()` needs no
  injection context). Each event raises
  `toasts.show(cue.announce ?? cue.chip, kind, undefined, { kind: 'trade', id: cue.id })`:
  the time comes from `TOAST_MS[kind]` (12s for `alert`/`fill`/`expired`,
  15s for `target`/`stop`/`gap`); the target opens the trade through
  V254-9's `toastTargetLink` (`/dashboard?trade=<id>`). `cue.chip` is only
  the type-level fallback: `announce` never fires for a null text.
- The shell starts the bridge in its constructor, beside
  `inject(VoiceNotifier).start()`, exactly as v227 starts the voice
  notifier (the shell exists exactly while a session does).

- [ ] **Step 1: Write the failing service tests**

`frontend/src/app/ui/attention/attention.service.spec.ts`: add `afterEach`
to the `vitest` import if it is not there, and append (the `service` and
`memory` helpers are the file's own, from V253-11):

```ts
describe('AttentionService onEvent (spec v254 §4, Handoff 1)', () => {
  const said = (kind: AttentionCue['kind'], id: string, announce: string | null, assertive = false): AttentionCue =>
    ({ kind, id, chip: kind, announce, assertive });

  afterEach(() => {
    vi.useRealTimers();
    TestBed.resetTestingModule();
  });

  it('tells a listener once per announced cue, after speaking it, until it unsubscribes', () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    const svc = service(memory([]));
    const heard: string[] = [];
    const spoken: string[] = [];
    const off = svc.onEvent((cue) => {
      heard.push(`${cue.kind}:${cue.id}`);
      spoken.push(`${svc.politeMessage()}|${svc.assertiveMessage()}`);
    });
    svc.announce(said('filled', 'a', 'AAPL entry filled'));
    svc.announce(said('filled', 'a', 'AAPL entry filled'));
    svc.announce(said('stale', 'd', null));
    svc.announce(said('stop', '', 'kind-only', true));
    svc.announce(said('stop', 'c', 'NVDA stop hit, −1.0R', true));
    expect(heard).toEqual(['filled:a', 'stop:c']);
    expect(spoken).toEqual(['AAPL entry filled|', 'AAPL entry filled|NVDA stop hit, −1.0R']);
    off();
    svc.announce(said('tp1', 'b', 'MSFT TP1 hit'));
    expect(heard).toEqual(['filled:a', 'stop:c']);
    expect(svc.politeMessage()).toBe('AAPL entry filled. MSFT TP1 hit');
  });

  it('serves several listeners in order; one leaving keeps the other; announcing works with none', () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    const svc = service(memory([]));
    const order: string[] = [];
    const offFirst = svc.onEvent((cue) => order.push(`first:${cue.id}`));
    const offSecond = svc.onEvent((cue) => order.push(`second:${cue.id}`));
    svc.announce(said('gap', 'g1', 'TSLA gapped through the stop', true));
    offFirst();
    offFirst();
    svc.announce(said('expired', 'e1', 'AMD plan expired'));
    offSecond();
    expect(() => svc.announce(said('new', 'n1', 'New alert: QQQ'))).not.toThrow();
    expect(order).toEqual(['first:g1', 'second:g1', 'second:e1']);
    expect(svc.politeMessage()).toBe('AMD plan expired. New alert: QQQ');
  });
});
```

- [ ] **Step 2: Write the failing bridge spec**

`frontend/src/app/shell/attention-toasts.spec.ts`:

```ts
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ATTENTION_KINDS, AttentionCue, AttentionKind } from '../ui/attention/attention';
import { ATTENTION_STORAGE, AttentionService } from '../ui/attention/attention.service';
import { ATTENTION_TOAST_KIND, AttentionToasts } from './attention-toasts';
import { TOAST_MS, TOAST_VISIBLE, ToastService, isAttentionKind } from './toast.service';

const cue = (kind: AttentionKind, id: string, announce: string | null = `${kind} ${id}`): AttentionCue =>
  ({ kind, id, chip: kind.toUpperCase(), announce, assertive: kind === 'stop' || kind === 'gap' });

describe('AttentionToasts (spec v254 §4, Handoff 1)', () => {
  let attention: AttentionService;
  let toasts: ToastService;
  let bridge: AttentionToasts;

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'Date'] });
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), { provide: ATTENTION_STORAGE, useValue: null }],
    });
    attention = TestBed.inject(AttentionService);
    toasts = TestBed.inject(ToastService);
    bridge = TestBed.inject(AttentionToasts);
  });

  afterEach(() => {
    TestBed.resetTestingModule();
    vi.useRealTimers();
  });

  it('maps every attention kind; near and stale raise nothing', () => {
    expect(ATTENTION_TOAST_KIND).toEqual({
      new: 'alert', filled: 'fill', tp1: 'target', tp2: 'target', stop: 'stop',
      gap: 'gap', expired: 'expired', near: null, stale: null,
    });
    expect(Object.keys(ATTENTION_TOAST_KIND).sort()).toEqual([...ATTENTION_KINDS].sort());
    for (const kind of Object.values(ATTENTION_TOAST_KIND)) {
      if (kind !== null) expect(isAttentionKind(kind)).toBe(true);
    }
  });

  it('raises nothing before start()', () => {
    attention.announce(cue('filled', 'p1'));
    expect(toasts.toasts()).toEqual([]);
  });

  it('raises one toast per announced event, with its text, kind, time and trade target', () => {
    bridge.start();
    attention.announce(cue('filled', 'p1', 'AAPL entry filled'));
    expect(toasts.toasts()).toEqual([{
      id: expect.any(Number), kind: 'fill', message: 'AAPL entry filled',
      target: { kind: 'trade', id: 'p1' }, ms: TOAST_MS.fill, paused: false,
    }]);
    vi.advanceTimersByTime(TOAST_MS.fill! - 1);
    expect(toasts.toasts().length).toBe(1);
    vi.advanceTimersByTime(1);
    expect(toasts.toasts()).toEqual([]);
  });

  it('turns new into alert and tp1/tp2 into target, and keeps stop, gap and expired', () => {
    bridge.start();
    const events = [['new', 'a'], ['tp1', 'b'], ['tp2', 'c'], ['stop', 'd'], ['gap', 'e'], ['expired', 'f']] as const;
    for (const [kind, id] of events) attention.announce(cue(kind, id));
    expect(toasts.toasts().map((t) => [t.kind, t.target?.id, t.ms])).toEqual([
      ['alert', 'a', 12000], ['target', 'b', 15000], ['target', 'c', 15000],
      ['stop', 'd', 15000], ['gap', 'e', 15000], ['expired', 'f', 12000],
    ]);
  });

  it('stays silent for near, stale, kind-only cues and a repeat of an event, even after dismissal', () => {
    bridge.start();
    attention.announce(cue('near', 'a', 'AAPL near its stop'));
    attention.announce(cue('stale', 'b', 'Prices are stale'));
    attention.announce(cue('stop', '', 'kind-only'));
    attention.announce(cue('filled', 'p1'));
    expect(toasts.toasts().map((t) => t.kind)).toEqual(['fill']);
    toasts.dismiss(toasts.toasts()[0].id);
    attention.announce(cue('filled', 'p1'));
    expect(toasts.toasts()).toEqual([]);
  });

  it('subscribes once however often start() runs', () => {
    bridge.start();
    bridge.start();
    attention.announce(cue('gap', 'p1'));
    expect(toasts.toasts().length).toBe(1);
  });

  it('stacks a burst after a reload as four visible plus the rest hidden', () => {
    bridge.start();
    for (let i = 0; i < 10; i++) attention.announce(cue('filled', `p${i}`));
    expect(toasts.visible().length).toBe(TOAST_VISIBLE);
    expect(toasts.visible()[0].target).toEqual({ kind: 'trade', id: 'p9' });
    expect(toasts.hiddenCount()).toBe(6);
  });

  it('unsubscribes when its injector is destroyed', () => {
    const off = vi.fn();
    vi.spyOn(attention, 'onEvent').mockReturnValue(off);
    bridge.start();
    expect(off).not.toHaveBeenCalled();
    TestBed.resetTestingModule();
    expect(off).toHaveBeenCalledTimes(1);
  });
});
```

- [ ] **Step 3: Write the failing shell tests**

`frontend/src/app/shell/shell.spec.ts`: add `ATTENTION_STORAGE` to the
`../ui/attention/attention.service` import (V253-13b added it for
`AttentionService`), and add
`import { AttentionToasts } from './attention-toasts';` and, if absent,
`import { ToastService } from './toast.service';`. Append:

```ts
describe('shell attention toasts (v254 §4)', () => {
  it('starts the attention bridge once, when the shell is created', () => {
    const start = vi.fn();
    TestBed.configureTestingModule({
      providers: [...shellProviders(), { provide: AttentionToasts, useValue: { start } }],
    });
    createShell().detectChanges();
    expect(start).toHaveBeenCalledTimes(1);
  });

  it('shows an attention event as one silent toast while the live region speaks it once', () => {
    TestBed.configureTestingModule({
      providers: [...shellProviders(), { provide: ATTENTION_STORAGE, useValue: null }],
    });
    const fixture = createShell();
    fixture.detectChanges();
    TestBed.inject(AttentionService).announce({
      kind: 'filled', id: 'p2', chip: 'FILLED', announce: 'AAPL entry filled', assertive: false,
    });
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const toast = el.querySelector('sb-toast-host div.toast.fill')!;
    expect(toast.querySelector('.toast-message')!.textContent!.trim()).toBe('AAPL entry filled');
    expect(toast.hasAttribute('role')).toBe(false);
    expect(el.querySelectorAll(
      'sb-toast-host [aria-live], sb-toast-host [role="status"], sb-toast-host [role="alert"]',
    ).length).toBe(0);
    expect(el.querySelector('.att-live[aria-live="polite"]')!.textContent!.trim()).toBe('AAPL entry filled');
    const service = TestBed.inject(ToastService);
    service.toasts().forEach((t) => service.dismiss(t.id));
  });
});
```

- [ ] **Step 4: Run the specs to verify they fail**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/attention/attention.service.spec.ts \
  --include src/app/shell/attention-toasts.spec.ts --include src/app/shell/shell.spec.ts
```

Expected: FAIL — `onEvent` is not a function; `./attention-toasts` does not
exist; the shell raises no `div.toast.fill`.

- [ ] **Step 5: Implement the hook**

`frontend/src/app/ui/attention/attention.service.ts`, in the class beside the
other announcement fields (after `clearTimer`):

```ts
  private readonly listeners = new Set<(cue: AttentionCue) => void>();

  /** v254 §4: called once per cue, when announce() speaks it. Returns the unsubscribe. */
  onEvent(listener: (cue: AttentionCue) => void): () => void {
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  }
```

and as the last statement of `announce(cue)`, after the `setTimeout(…)`
that clears the regions:

```ts
    for (const listener of [...this.listeners]) listener(cue);
```

No other line of the file changes.

- [ ] **Step 6: Implement the bridge**

`frontend/src/app/shell/attention-toasts.ts`:

```ts
import { DestroyRef, Injectable, inject } from '@angular/core';

import { AttentionCue, AttentionKind } from '../ui/attention/attention';
import { AttentionService } from '../ui/attention/attention.service';
import { AttentionToastKind, ToastService } from './toast.service';

/**
 * Spec v254 §4, Handoff 1: which attention events raise a toast. near and
 * stale describe a state, not an event, so they glow (v253) but never toast.
 */
export const ATTENTION_TOAST_KIND: Readonly<Record<AttentionKind, AttentionToastKind | null>> = {
  new: 'alert',
  filled: 'fill',
  tp1: 'target',
  tp2: 'target',
  stop: 'stop',
  gap: 'gap',
  expired: 'expired',
  near: null,
  stale: null,
};

/**
 * Raises a toast for each attention event v253 announces. The dedupe is
 * AttentionService.announce()'s own (once per cue per page load), and the
 * toast stays silent: v253's live region has already spoken the event.
 */
@Injectable({ providedIn: 'root' })
export class AttentionToasts {
  private readonly attention = inject(AttentionService);
  private readonly toasts = inject(ToastService);
  private readonly destroyRef = inject(DestroyRef);
  private started = false;

  /** Called once by the shell; later calls do nothing. */
  start(): void {
    if (this.started) return;
    this.started = true;
    const off = this.attention.onEvent((cue) => this.raise(cue));
    this.destroyRef.onDestroy(off);
  }

  private raise(cue: AttentionCue): void {
    const kind = ATTENTION_TOAST_KIND[cue.kind];
    if (kind === null) return;
    this.toasts.show(cue.announce ?? cue.chip, kind, undefined, { kind: 'trade', id: cue.id });
  }
}
```

- [ ] **Step 7: Start it from the shell**

`frontend/src/app/shell/shell.ts`: add
`import { AttentionToasts } from './attention-toasts';` beside the
`./toast-host` import, and in the constructor, directly after
`inject(VoiceNotifier).start();`:

```ts
    // v254 §4: attention events (fills, targets, stops, gaps, expiries, new
    // alerts) raise a toast that opens the trade. Root service; start() is
    // idempotent.
    inject(AttentionToasts).start();
```

- [ ] **Step 8: Run the specs to verify they pass**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/attention/attention.service.spec.ts \
  --include src/app/shell/attention-toasts.spec.ts --include src/app/shell/shell.spec.ts \
  --include src/app/shell/toast.service.spec.ts --include src/app/shell/toast-host.spec.ts \
  --include src/app/ui/attention/attention.directive.spec.ts
grep -cP "\x08" frontend/src/app/ui/attention/attention.service.ts frontend/src/app/ui/attention/attention.service.spec.ts \
  frontend/src/app/shell/attention-toasts.ts frontend/src/app/shell/attention-toasts.spec.ts frontend/src/app/shell/shell.spec.ts
```

Expected: PASS, v253's announcement and directive cases unchanged; every
grep count `0`.

- [ ] **Step 9: Check at every width**

Playwright against the dev server (`ng serve`, so `window.ng` exists; log in
with `.env` credentials loaded inside the script, never printed or passed on
a command line). On `/app/dashboard` raise two events through the shell's
own `AttentionService`:
`page.evaluate(() => { const el = document.querySelector('sb-shell'); const shell = (window as any).ng.getComponent(el); shell.attention.announce({ kind: 'filled', id: 'probe-1', chip: 'FILLED', announce: 'AAPL entry filled', assertive: false }); shell.attention.announce({ kind: 'stop', id: 'probe-2', chip: 'STOP', announce: 'NVDA stop hit, −1.0R', assertive: true }); (window as any).ng.applyChanges(el); })`
and screenshot at 390, 768, 1023, 1024, 1440 and 1920: two toasts, newest
(Stop hit) on top, icon + label + message, bottom-right from 640 and top
with 12px gutters at 390; clicking the Filled body navigates to
`/dashboard?trade=probe-1` and dismisses it (the probe id is not a real
trade, so no detail opens — expected); no sideways scroll; the polite and
assertive `.att-live` regions each carry their text once. Nothing is
committed from this step.

- [ ] **Step 10: Commit**

```bash
git add frontend/src/app/ui/attention/attention.service.ts frontend/src/app/ui/attention/attention.service.spec.ts
git commit -m "feat(ui): AttentionService.onEvent fires once per announced cue (V254-10)"
git add frontend/src/app/shell/attention-toasts.ts frontend/src/app/shell/attention-toasts.spec.ts frontend/src/app/shell/shell.ts frontend/src/app/shell/shell.spec.ts
git commit -m "feat(ui): attention events raise silent toasts that open the trade (V254-10)"
```
