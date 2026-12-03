# v253 Part 4b — Attention: the off-screen count chip, announcements and the shell's live regions

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v253-motion-attention-glow-and-loading-design.md](../../specs/implemented/2026-11-26-v253-motion-attention-glow-and-loading-design.md)
**Index:** [2026-11-26-v253-motion-attention-glow-and-loading_0-index.md](2026-11-26-v253-motion-attention-glow-and-loading_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and the `## Handoff` decisions bind every task below (here Handoff 15, 17, 31 and 32).

Task V253-13b, split off Part 4 (`_4-attention-core.md`) only because that file would pass 1500 lines. Run it after V253-13 and before Part 5. Paths, test commands and browser rules are Part 4's: post-v252 paths, `node frontend/scripts/ng-test.mjs frontend --include <spec>`, Playwright through `node frontend/scripts/browse.mjs` on a local instance built from `.env`, no credential printed. No task runs the full suite; CI does.

# Phase 7 — Attention core (continued)

### Task V253-13b: Off-screen count chip, announcements, shell live regions

**Model:** sonnet — given code for a service extension, a two-line directive change, one small component and a shell markup addition.

**Files:**
- Modify: `frontend/src/app/ui/attention/attention.service.ts` + `attention.service.spec.ts`
- Modify: `frontend/src/app/ui/attention/attention.directive.ts` + `attention.directive.spec.ts`
- Create: `frontend/src/app/ui/attention/attention-count.ts` + `attention-count.component.scss` + `attention-count.spec.ts`
- Modify: `frontend/src/app/shell/shell.ts` + `shell.html` + `shell.component.scss` + `shell.spec.ts`

**Interfaces:**
- Consumes: V253-11/12 `AttentionCue`, `seenKey`, `AttentionService`, `SbAttention` (its `watch`, `endHalo`, `clear`, `show`), the spec helpers `service`, `memory`, `cue` (service spec) and `FakeIO`, `render`, `hosts` (directive spec); V253-4 `MotionService.animate`; V253-10's `.route-status` rule in `shell.component.scss`; `Button` (`button[sb-button]`), the global `.sb-hit`.
- Produces: `AttentionService.offscreen: Signal<ReadonlyMap<string, Element>>`, `setOffscreen(key: string, el: Element | null): void`, `offscreenIn(scope: Element): number`, `jumpTo(scope: Element): void`, `announce(cue: AttentionCue): void`, `politeMessage: Signal<string>`, `assertiveMessage: Signal<string>`, `ANNOUNCE_CLEAR_MS = 4000`; `AttentionCount` (`sb-attention-count`, `scope = input.required<Element>()`, a `button.att-count.sb-hit` reading `N new ↓`, absent at 0); shell `.att-live` regions (one `aria-live="polite"`, one `aria-live="assertive"`).

- [ ] **Step 1: Write the failing tests — service and directive**

Append to `frontend/src/app/ui/attention/attention.service.spec.ts`:

```ts
describe('AttentionService off-screen registry (spec §2.2)', () => {
  it('counts the waiting rows inside a scope and jumps to the first in document order', () => {
    const svc = service(memory([]));
    const scope = document.createElement('div');
    const [a, b, outside] = [document.createElement('p'), document.createElement('p'), document.createElement('p')];
    scope.append(a, b);
    a.scrollIntoView = vi.fn();
    b.scrollIntoView = vi.fn();
    svc.setOffscreen('stop:b', b);
    svc.setOffscreen('new:a', a);
    svc.setOffscreen('new:x', outside);
    expect([svc.offscreenIn(scope), svc.offscreen().size]).toEqual([2, 3]);
    svc.jumpTo(scope);
    expect(a.scrollIntoView).toHaveBeenCalledWith({ block: 'center', behavior: 'auto' });
    expect(b.scrollIntoView).not.toHaveBeenCalled();
    const before = svc.offscreen();
    svc.setOffscreen('new:a', a);
    expect(svc.offscreen()).toBe(before);
    svc.setOffscreen('new:a', null);
    svc.setOffscreen('stop:b', null);
    expect(svc.offscreenIn(scope)).toBe(0);
    expect(() => svc.jumpTo(scope)).not.toThrow();
  });
});

describe('AttentionService announcements (spec §2.2)', () => {
  const said = (kind: AttentionCue['kind'], id: string, announce: string | null, assertive = false): AttentionCue =>
    ({ kind, id, chip: kind, announce, assertive });

  it('speaks each event once per page load, stops and gaps assertively, then clears', () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    const svc = service(memory([]));
    svc.announce(said('filled', 'a', 'AAPL entry filled'));
    svc.announce(said('tp1', 'b', 'MSFT TP1 hit'));
    svc.announce(said('stop', 'c', 'NVDA stop hit, −1.0R', true));
    svc.announce(said('filled', 'a', 'AAPL entry filled'));
    svc.announce(said('stale', 'd', null));
    svc.announce(said('stop', '', 'kind-only', true));
    expect([svc.politeMessage(), svc.assertiveMessage()]).toEqual(['AAPL entry filled. MSFT TP1 hit', 'NVDA stop hit, −1.0R']);
    vi.advanceTimersByTime(ANNOUNCE_CLEAR_MS);
    expect([svc.politeMessage(), svc.assertiveMessage()]).toEqual(['', '']);
    svc.announce(said('filled', 'a', 'AAPL entry filled'));
    expect(svc.politeMessage()).toBe('');
    vi.useRealTimers();
  });
});
```

(add `ANNOUNCE_CLEAR_MS` to its `./attention.service` import).

Append to `frontend/src/app/ui/attention/attention.directive.spec.ts` (inside
`describe('sbAttention …')`):

```ts
  it('registers an off-screen row for the count chip and drops it when it scrolls in', () => {
    vi.stubGlobal('IntersectionObserver', FakeIO);
    render((h) => h.cues.set([cue('stop', 'p1')]));
    const svc = TestBed.inject(AttentionService);
    FakeIO.last.emit(false);
    expect(svc.offscreen().get('stop:p1')).toBe(hosts()[0]);
    FakeIO.last.emit(true);
    expect(svc.offscreen().size).toBe(0);
    FakeIO.last.emit(false);
    render((h) => h.cues.set([null]));
    expect(svc.offscreen().size).toBe(0);
  });

  it('announces a cue once, even when it is drawn again', () => {
    const svc = TestBed.inject(AttentionService);
    const spoken: AttentionCue = { ...cue('gap', 'p1'), announce: 'AAPL gapped through stop', assertive: true };
    render((h) => h.cues.set([spoken]));
    render((h) => h.cues.set([null]));
    render((h) => h.cues.set([spoken]));
    expect(svc.assertiveMessage()).toBe('AAPL gapped through stop');
  });
```

- [ ] **Step 2: Write the failing tests — the count chip and the shell**

`frontend/src/app/ui/attention/attention-count.spec.ts`:

```ts
import { Component, provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it, vi } from 'vitest';

import { AttentionCount } from './attention-count';
import { ATTENTION_STORAGE, AttentionService } from './attention.service';

@Component({
  imports: [AttentionCount],
  template: `<section #scope><sb-attention-count [scope]="scope" /><p class="row">a</p><p class="row">b</p></section><p class="away">c</p>`,
})
class Host {}

describe('sb-attention-count (spec v253 §2.2)', () => {
  it('shows N new ↓ for rows waiting off screen in its scope, jumps on tap, and hides at 0', () => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), { provide: ATTENTION_STORAGE, useValue: null }] });
    const fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const svc = TestBed.inject(AttentionService);
    const [a, b] = [...el.querySelectorAll<HTMLElement>('.row')];
    a.scrollIntoView = vi.fn();
    expect(el.querySelector('.att-count')).toBeNull();
    svc.setOffscreen('stop:a', a);
    svc.setOffscreen('new:b', b);
    svc.setOffscreen('new:c', el.querySelector('.away')!);
    fixture.detectChanges();
    const button = el.querySelector<HTMLButtonElement>('button.att-count')!;
    expect(button.textContent!.replace(/\s+/g, ' ').trim()).toBe('2 new ↓');
    expect(button.classList.contains('sb-hit')).toBe(true);
    expect(button.getAttribute('aria-label')).toBe('2 new events off screen, jump to the first');
    button.click();
    expect(a.scrollIntoView).toHaveBeenCalled();
    svc.setOffscreen('stop:a', null);
    svc.setOffscreen('new:b', null);
    fixture.detectChanges();
    expect(el.querySelector('.att-count')).toBeNull();
  });
});
```

`frontend/src/app/shell/shell.spec.ts`: add
`import { AttentionService } from '../ui/attention/attention.service';` and
append:

```ts
describe('shell attention live regions (v253 §2.2)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: shellProviders() }));

  it('holds one polite and one assertive region and speaks into them', () => {
    const fixture = createShell();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const region = (mode: string) => el.querySelectorAll(`.att-live[aria-live="${mode}"]`);
    expect([region('polite').length, region('assertive').length]).toEqual([1, 1]);
    const attention = TestBed.inject(AttentionService);
    attention.announce({ kind: 'stop', id: 'p1', chip: 'STOP', announce: 'NVDA stop hit, −1.0R', assertive: true });
    attention.announce({ kind: 'filled', id: 'p2', chip: 'FILLED', announce: 'AAPL entry filled', assertive: false });
    fixture.detectChanges();
    expect(region('assertive')[0].textContent!.trim()).toBe('NVDA stop hit, −1.0R');
    expect(region('polite')[0].textContent!.trim()).toBe('AAPL entry filled');
    expect(region('polite')[0].getAttribute('aria-atomic')).toBe('true');
  });
});
```

- [ ] **Step 3: Run the tests to verify they fail**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/attention/attention.service.spec.ts --include src/app/ui/attention/attention.directive.spec.ts --include src/app/ui/attention/attention-count.spec.ts --include src/app/shell/shell.spec.ts
```

Expected: FAIL — `setOffscreen`, `announce`, `./attention-count` and the
`.att-live` regions do not exist.

- [ ] **Step 4: Implement — the service**

`frontend/src/app/ui/attention/attention.service.ts`: add
`import { MotionService } from '../motion/motion.service';`, export
`export const ANNOUNCE_CLEAR_MS = 4000;` below `SEEN_LIMIT`, and add to the
class after `releaseHalo()`:

```ts
  private readonly motion = inject(MotionService);
  private readonly away = signal<ReadonlyMap<string, Element>>(new Map());
  /** Persistent cues whose halo waits for their row to scroll in (spec §2.2). */
  readonly offscreen: Signal<ReadonlyMap<string, Element>> = this.away.asReadonly();
  private readonly announced = new Set<string>();
  private readonly polite = signal('');
  private readonly assertive = signal('');
  readonly politeMessage: Signal<string> = this.polite.asReadonly();
  readonly assertiveMessage: Signal<string> = this.assertive.asReadonly();
  private clearTimer: ReturnType<typeof setTimeout> | undefined;

  setOffscreen(key: string, el: Element | null): void {
    const map = this.away();
    if ((map.get(key) ?? null) === el) return;
    const next = new Map(map);
    if (el) next.set(key, el);
    else next.delete(key);
    this.away.set(next);
  }

  offscreenIn(scope: Element): number {
    return this.waitingIn(scope).length;
  }

  jumpTo(scope: Element): void {
    this.waitingIn(scope)[0]?.scrollIntoView?.({ block: 'center', behavior: this.motion.animate() ? 'smooth' : 'auto' });
  }

  /** Once per event per page load; stop and gap interrupt (spec §2.2). Batched until ANNOUNCE_CLEAR_MS of quiet. */
  announce(cue: AttentionCue): void {
    const key = seenKey(cue);
    if (!cue.announce || !cue.id || this.announced.has(key)) return;
    this.announced.add(key);
    const text = cue.announce;
    (cue.assertive ? this.assertive : this.polite).update((now) => (now ? `${now}. ${text}` : text));
    clearTimeout(this.clearTimer);
    this.clearTimer = setTimeout(() => {
      this.polite.set('');
      this.assertive.set('');
    }, ANNOUNCE_CLEAR_MS);
  }

  private waitingIn(scope: Element): Element[] {
    return [...this.away().values()]
      .filter((el) => scope.contains(el))
      .sort((a, b) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1));
  }
```

and in `listen()`, beside the storage listener's removal, add
`clearTimeout(this.clearTimer);` to the `onDestroy` callback.

- [ ] **Step 5: Implement — the directive**

`frontend/src/app/ui/attention/attention.directive.ts`:

1. In `show()`, after the `classList.add(…)` line: `this.attention.announce(next);`
2. `watch()`'s observer becomes

```ts
    const key = seenKey(cue);
    this.observer = new IntersectionObserver((entries) => {
      const visible = entries[entries.length - 1].isIntersecting;
      this.attention.setOffscreen(key, visible || this.haloing ? null : this.host);
      if (visible) request();
      else if (!this.haloing) this.attention.releaseHalo(key, false);
    });
```

3. In `clear()`'s `if (old)` branch, first line:
   `this.attention.setOffscreen(seenKey(old), null);`

- [ ] **Step 6: Implement — the count chip and the shell**

`frontend/src/app/ui/attention/attention-count.ts`:

```ts
import { ChangeDetectionStrategy, Component, computed, inject, input } from '@angular/core';

import { Button } from '../button';
import { AttentionService } from './attention.service';

/** Spec v253 §2.2: "2 new ↓" in a panel header while cues wait off screen; a tap scrolls to the first. */
@Component({
  selector: 'sb-attention-count',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Button],
  template: `
    @if (count() > 0) {
      <button sb-button variant="chip" type="button" class="att-count sb-hit" [attr.aria-label]="label()" (click)="jump()">
        {{ count() }} new <span aria-hidden="true">↓</span>
      </button>
    }`,
  styleUrl: './attention-count.component.scss',
})
export class AttentionCount {
  readonly scope = input.required<Element>();
  private readonly attention = inject(AttentionService);
  protected readonly count = computed(() => this.attention.offscreenIn(this.scope()));
  protected readonly label = computed(() => `${this.count()} new ${this.count() === 1 ? 'event' : 'events'} off screen, jump to the first`);

  protected jump(): void {
    this.attention.jumpTo(this.scope());
  }
}
```

The host passes the panel element: `<sb-attention-count panel-actions [scope]="panel" />`
(V253-14): a template reference to the element, or `viewChild(…)().nativeElement`.

`frontend/src/app/ui/attention/attention-count.component.scss`:

```scss
.att-count {
  color: var(--accent);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
```

`frontend/src/app/shell/shell.ts`: add
`import { AttentionService } from '../ui/attention/attention.service';` and,
beside `routeLoading`, `protected readonly attention = inject(AttentionService);`.

`frontend/src/app/shell/shell.html`: directly above `<sb-toast-host />` add

```html
  <!-- v253 §2.2: each attention event is spoken once; stops and gaps interrupt. -->
  <div class="att-live" aria-live="polite" aria-atomic="true">{{ attention.politeMessage() }}</div>
  <div class="att-live" aria-live="assertive" aria-atomic="true">{{ attention.assertiveMessage() }}</div>
```

`frontend/src/app/shell/shell.component.scss`: the V253-10 rule's selector
`.route-status` becomes `.route-status, .att-live` (same visually hidden body).

- [ ] **Step 7: Run the tests to verify they pass**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/ui/attention/attention.service.spec.ts --include src/app/ui/attention/attention.directive.spec.ts --include src/app/ui/attention/attention-count.spec.ts --include src/app/shell/shell.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/type-gates.spec.ts
grep -cP "\x08" frontend/src/app/ui/attention/*.ts frontend/src/app/shell/shell.spec.ts
```

Expected: PASS (`primitives.spec.ts` accepts the button: it is an
`sb-button`); every grep count `0`.

- [ ] **Step 8: Three widths**

The live regions are visually hidden; check that the shell is unchanged:
`node frontend/scripts/browse.mjs shots --base <local> --out logs/v253/shots-13b --path /app/dashboard --widths 1440,820,390`
— expected: same layout as before, no sideways scroll, nothing new visible.
The count chip first renders in V253-14, which checks it at all three widths
(44px tall on touch through `.sb-hit`).

- [ ] **Step 9: Commit**

```bash
git add frontend/src/app/ui/attention/attention.service.ts frontend/src/app/ui/attention/attention.service.spec.ts frontend/src/app/ui/attention/attention.directive.ts frontend/src/app/ui/attention/attention.directive.spec.ts
git commit -m "feat(ui): off-screen registry and once-per-load announcements for attention cues (V253-13b)"
git add frontend/src/app/ui/attention/attention-count.ts frontend/src/app/ui/attention/attention-count.component.scss frontend/src/app/ui/attention/attention-count.spec.ts
git commit -m "feat(ui): sb-attention-count -- N new, tap to jump (V253-13b)"
git add frontend/src/app/shell/shell.ts frontend/src/app/shell/shell.html frontend/src/app/shell/shell.component.scss frontend/src/app/shell/shell.spec.ts
git commit -m "feat(ui): shell polite and assertive live regions for attention events (V253-13b)"
```

