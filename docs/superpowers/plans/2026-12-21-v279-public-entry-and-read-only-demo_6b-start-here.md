# v279 — Public entry page and read-only demo, part 6b: Start here

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [`2026-12-21-v279-public-entry-and-read-only-demo-design.md`](../specs/2026-12-21-v279-public-entry-and-read-only-demo-design.md)

**Index:** [`_0-index.md`](2026-12-21-v279-public-entry-and-read-only-demo_0-index.md) for the goal, the global
constraints, `## Parallelisation`, `## Handoff` and the task ledger. This file continues part 6
([`_6-demo-in-app.md`](2026-12-21-v279-public-entry-and-read-only-demo_6-demo-in-app.md), V279-19..V279-21), split off
only for the 1500-line cap: V279-22 (the Start here panel) and V279-22b (its mount on the Dashboard), split for the
20 KB task cap. Part 6's header lists the decisions both files rely on (Start here in `[page-scope]` as the single
root of an `@if`; the trade stop's row choice).

Frontend verification is the narrow run: `node frontend/scripts/ng-test.mjs frontend --include <spec>` from the
repository root. No task runs the full suite.

# Phase 6b — Start here

### Task V279-22: "Start here" panel component and its stops

**Model:** sonnet — one new presentational panel with two layouts, three pure helpers and session-storage dismissal.

**Files:**
- Create: `frontend/src/app/workspaces/dashboard/panels/start-here.ts`, `frontend/src/app/workspaces/dashboard/panels/start-here.component.scss`, `frontend/src/app/workspaces/dashboard/panels/start-here.spec.ts`

**Interfaces:**
- Consumes: `ViewportService.isNarrow` (below 1024, today); `Button`, `Icon` (`expand`, `close`), `RouterLink`.
- Produces (`panels/start-here.ts`), consumed by V279-22b and V279-24:
  - `export interface StartHereStop { label: string; link: string; fragment?: string }`
  - `export const START_HERE_DISMISSED_KEY = 'sb.startHere.dismissed';` (sessionStorage, value `'1'`)
  - `export const POSITIONS_FRAGMENT = 'open-positions';`
  - `export function startHereStops(firstOpenId: string | null, latestClosedId: string | null): readonly StartHereStop[]`
  - `export function startHereTradeIds(rows: readonly { id: string; status: string; closed_at: string | null }[]): { firstOpenId: string | null; latestClosedId: string | null }`
  - `export function startHereDismissed(): boolean` (blocked storage reads as not dismissed)
  - `StartHere` (`sb-start-here`): `stops = input.required<readonly StartHereStop[]>()`, `dismissed = output<void>()`.
  V279-24's audit drives it by `sb-start-here`, `.disclosure` and `.dismiss`.

**Behaviour decided here (spec §2.4, index Handoff):**

| Stop | Link |
|---|---|
| Open positions | `/dashboard#open-positions` — the positions panel, scrolled into view and focused |
| A trade | `/trades/<id>`: the first `ACTIVE` or `PARTIAL` row, else the `CLOSED` row with the latest `closed_at`, else `/trades` |
| Analytics | `/insights/analytics` |
| Risk | `/risk` |
| Guide | `/guide` |

- **From 1024:** one row, at least 44px tall: the title "Start here", the five stops as link buttons, a Dismiss icon
  button at the end. **Below 1024:** one 44px disclosure row "Start here · 5 stops", closed by default, with the
  Dismiss button beside it; opened, the stops are stacked 44px rows under it.
- **Who sees it:** a demo session only (`isDemo()`), never the partner or a named viewer, and not once dismissed in
  this browser session. It projects into `[page-scope]` as the single root of an `@if`, so for everyone else the
  scope row stays `:empty` and hidden (the existing "nothing in the scope bar" tests keep passing).
- **Dismiss** writes `'1'` under `START_HERE_DISMISSED_KEY`, emits `dismissed`, and the Dashboard unmounts the panel
  and moves focus to the positions panel (`#open-positions`, `tabindex="-1"`), so focus is never stranded.
- The Open positions stop updates the URL through `routerLink` + `fragment`; the app has no router anchor
  scrolling, so the panel scrolls the target into view and focuses it itself.

- [ ] **Step 1: Write the panel spec**

Create `frontend/src/app/workspaces/dashboard/panels/start-here.spec.ts`:

```ts
import { Component, WritableSignal, provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ViewportService } from '../../../ui/breakpoints';
import { componentCss } from '../../../ui/testing/component-css';
import {
  POSITIONS_FRAGMENT, START_HERE_DISMISSED_KEY, StartHere, startHereDismissed, startHereStops, startHereTradeIds,
} from './start-here';

describe('startHereStops (v279 §2.4)', () => {
  it('names five stops in the spec order', () => {
    expect(startHereStops(null, null).map((s) => s.label))
      .toEqual(['Open positions', 'A trade', 'Analytics', 'Risk', 'Guide']);
  });

  it.each([
    { open: 'a1', closed: 'c1', link: '/trades/a1' },
    { open: null, closed: 'c1', link: '/trades/c1' },
    { open: null, closed: null, link: '/trades' },
  ])('sends "A trade" to $link (open $open, closed $closed)', ({ open, closed, link }) => {
    expect(startHereStops(open, closed)[1]).toEqual({ label: 'A trade', link });
  });

  it('points the other stops at their pages, the first at the positions panel', () => {
    const stops = startHereStops('a1', null);
    expect(stops[0]).toEqual({ label: 'Open positions', link: '/dashboard', fragment: POSITIONS_FRAGMENT });
    expect(stops.slice(2).map((s) => s.link)).toEqual(['/insights/analytics', '/risk', '/guide']);
  });
});

describe('startHereTradeIds', () => {
  const row = (id: string, status: string, closed_at: string | null = null) => ({ id, status, closed_at });

  it('takes the first open row (ACTIVE or PARTIAL), never a PENDING one', () => {
    expect(startHereTradeIds([row('p0', 'PENDING'), row('x1', 'PARTIAL'), row('a1', 'ACTIVE')]).firstOpenId).toBe('x1');
  });

  it('takes the closed row with the latest closed_at, whatever its place in the list', () => {
    const ids = startHereTradeIds([
      row('c1', 'CLOSED', '2026-12-01T15:00:00+00:00'),
      row('c2', 'CLOSED', '2026-12-18T15:00:00+00:00'),
      row('c3', 'CLOSED', null),
    ]);
    expect(ids).toEqual({ firstOpenId: null, latestClosedId: 'c2' });
  });

  it('answers nulls for no rows, or rows that are neither open nor closed', () => {
    expect(startHereTradeIds([])).toEqual({ firstOpenId: null, latestClosedId: null });
    expect(startHereTradeIds([row('e1', 'EXPIRED'), row('p1', 'PENDING')]))
      .toEqual({ firstOpenId: null, latestClosedId: null });
  });
});

describe('startHereDismissed', () => {
  beforeEach(() => sessionStorage.removeItem(START_HERE_DISMISSED_KEY));
  afterEach(() => vi.restoreAllMocks());

  it('reads the session flag', () => {
    expect(startHereDismissed()).toBe(false);
    sessionStorage.setItem(START_HERE_DISMISSED_KEY, '1');
    expect(startHereDismissed()).toBe(true);
  });

  it('treats blocked storage as not dismissed', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('blocked'); });
    expect(startHereDismissed()).toBe(false);
  });
});

/** Every stop's route resolves here, so a clicked link never ends in a NavigationError. */
@Component({ template: '' })
class Blank {}

describe('StartHere panel (v279 §2.4)', () => {
  let narrow: WritableSignal<boolean>;
  let fixture: ComponentFixture<StartHere>;
  let el: HTMLElement;

  beforeEach(() => {
    sessionStorage.removeItem(START_HERE_DISMISSED_KEY);
    narrow = signal(false);
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), provideRouter([{ path: '**', component: Blank }]),
        { provide: ViewportService, useValue: { isNarrow: narrow, isPhone: signal(false) } }],
    });
  });

  function render(): void {
    fixture = TestBed.createComponent(StartHere);
    fixture.componentRef.setInput('stops', startHereStops('a1', null));
    fixture.detectChanges();
    el = fixture.nativeElement as HTMLElement;
  }
  const links = () => [...el.querySelectorAll<HTMLAnchorElement>('a.stop')];

  it('is one row of five link buttons from 1024, titled "Start here"', () => {
    render();
    expect(el.querySelector('section')!.getAttribute('aria-labelledby')).toBe(el.querySelector('.title')!.id);
    expect(el.querySelector('.title')!.textContent!.trim()).toBe('Start here');
    expect(links().map((a) => a.getAttribute('href')))
      .toEqual(['/dashboard#open-positions', '/trades/a1', '/insights/analytics', '/risk', '/guide']);
    expect(el.querySelector('.disclosure')).toBeNull();
  });

  it('is a closed disclosure row below 1024, "Start here · 5 stops"', () => {
    narrow.set(true);
    render();
    const toggle = el.querySelector<HTMLButtonElement>('button.disclosure')!;
    expect(toggle.textContent!.replace(/\s+/g, ' ').trim()).toBe('Start here · 5 stops');
    expect(toggle.getAttribute('aria-expanded')).toBe('false');
    expect(links()).toHaveLength(0);
    toggle.click();
    fixture.detectChanges();
    expect(toggle.getAttribute('aria-expanded')).toBe('true');
    expect(el.querySelector(`#${toggle.getAttribute('aria-controls')}`)!.matches('ul.stops.stacked')).toBe(true);
    expect(links()).toHaveLength(5);
  });

  it.each([false, true])('dismisses for the session and says so (narrow: %s)', (isNarrow) => {
    narrow.set(isNarrow);
    render();
    const emitted: unknown[] = [];
    fixture.componentInstance.dismissed.subscribe(() => emitted.push(true));
    const dismiss = el.querySelector<HTMLButtonElement>('button.dismiss')!;
    expect(dismiss.getAttribute('aria-label')).toBe('Dismiss Start here');
    dismiss.click();
    expect(sessionStorage.getItem(START_HERE_DISMISSED_KEY)).toBe('1');
    expect(emitted).toHaveLength(1);
  });

  it('scrolls to and focuses the positions panel from the Open positions stop', () => {
    const target = document.createElement('div');
    target.id = POSITIONS_FRAGMENT;
    target.tabIndex = -1;
    target.scrollIntoView = vi.fn();
    document.body.append(target);
    try {
      render();
      links()[0].click();
      expect(target.scrollIntoView).toHaveBeenCalledTimes(1);
      expect(document.activeElement).toBe(target);
    } finally {
      target.remove();
    }
  });

  it('keeps every target at 44px on touch and the desktop row at 44px', () => {
    const css = componentCss('app/workspaces/dashboard/panels/start-here.ts');
    expect(css).toMatch(/\.row\s*\{[^}]*min-height:\s*44px/);
    expect(css).toMatch(/\.disclosure\s*\{[^}]*min-height:\s*44px/);
    expect(css).toMatch(/\.stacked a\.stop\s*\{[^}]*min-height:\s*44px/);
  });
});
```

- [ ] **Step 2: Run the spec to verify it fails**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/dashboard/panels/start-here.spec.ts`
Expected: FAIL — `./start-here` does not resolve.

- [ ] **Step 3: Implement the panel**

Create `frontend/src/app/workspaces/dashboard/panels/start-here.ts`:

```ts
import { DOCUMENT } from '@angular/common';
import { ChangeDetectionStrategy, Component, inject, input, output, signal } from '@angular/core';
import { RouterLink } from '@angular/router';

import { Button } from '../../../ui/button';
import { Icon } from '../../../ui/icon';
import { ViewportService } from '../../../ui/breakpoints';

/** One stop on the demo's tour (spec v279 §2.4). */
export interface StartHereStop {
  label: string;
  link: string;
  fragment?: string;
}

/** sessionStorage: this browser session dismissed Start here ('1'). */
export const START_HERE_DISMISSED_KEY = 'sb.startHere.dismissed';
/** The Dashboard's positions panel, the first stop's target. */
export const POSITIONS_FRAGMENT = 'open-positions';

const OPEN_STATUSES: ReadonlySet<string> = new Set(['ACTIVE', 'PARTIAL']);

/** The five stops, in the spec's order. "A trade" is the first open position,
 *  else the latest closed trade, else the Trades list. */
export function startHereStops(firstOpenId: string | null, latestClosedId: string | null): readonly StartHereStop[] {
  const tradeId = firstOpenId ?? latestClosedId;
  return [
    { label: 'Open positions', link: '/dashboard', fragment: POSITIONS_FRAGMENT },
    { label: 'A trade', link: tradeId ? `/trades/${tradeId}` : '/trades' },
    { label: 'Analytics', link: '/insights/analytics' },
    { label: 'Risk', link: '/risk' },
    { label: 'Guide', link: '/guide' },
  ];
}

/** From the Dashboard's newest-opened-first rows: the first open position and
 *  the closed trade with the latest `closed_at` (a row without one ranks last). */
export function startHereTradeIds(
  rows: readonly { id: string; status: string; closed_at: string | null }[],
): { firstOpenId: string | null; latestClosedId: string | null } {
  const firstOpenId = rows.find((row) => OPEN_STATUSES.has(row.status))?.id ?? null;
  const closed = rows.filter((row) => row.status === 'CLOSED');
  const stamp = (at: string | null) => (at ? Date.parse(at) || 0 : 0);
  const latest = closed.reduce<(typeof closed)[number] | null>(
    (best, row) => (best === null || stamp(row.closed_at) > stamp(best.closed_at) ? row : best), null);
  return { firstOpenId, latestClosedId: latest?.id ?? null };
}

/** True once this browser session dismissed the panel; blocked storage reads false. */
export function startHereDismissed(): boolean {
  try {
    return globalThis.sessionStorage.getItem(START_HERE_DISMISSED_KEY) === '1';
  } catch {
    return false;
  }
}

/**
 * "Start here" (spec v279 §2.4): a demo visitor's five-stop tour, on the
 * Dashboard in the row under the toolbar. From 1024 one 44px row of link
 * buttons; below 1024 one 44px disclosure row ("Start here · 5 stops"), closed
 * by default, whose stops open as stacked 44px rows. Dismiss hides it for the
 * browser session; the Dashboard decides who sees it (demo sessions only) and
 * where focus goes after.
 */
@Component({
  selector: 'sb-start-here',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, Button, Icon],
  template: `
    <section class="start-here" aria-labelledby="sb-start-here-title">
      <div class="row">
        @if (narrow()) {
          <button type="button" class="disclosure sb-hit" id="sb-start-here-title"
                  [class.open]="open()" [attr.aria-expanded]="open()" aria-controls="sb-start-here-stops"
                  (click)="open.set(!open())">
            <sb-icon name="expand" title="" [size]="20" />
            <span>Start here · {{ stops().length }} stops</span>
          </button>
        } @else {
          <h2 class="title" id="sb-start-here-title">Start here</h2>
          <ul class="stops" role="list">
            @for (stop of stops(); track stop.label) {
              <li><a class="stop sb-hit" [routerLink]="stop.link" [fragment]="stop.fragment" (click)="follow(stop)">{{ stop.label }}</a></li>
            }
          </ul>
        }
        <button sb-button variant="icon" type="button" class="dismiss" aria-label="Dismiss Start here" (click)="dismiss()">
          <sb-icon name="close" title="" />
        </button>
      </div>
      @if (narrow() && open()) {
        <ul class="stops stacked" id="sb-start-here-stops" role="list">
          @for (stop of stops(); track stop.label) {
            <li><a class="stop sb-hit" [routerLink]="stop.link" [fragment]="stop.fragment" (click)="follow(stop)">{{ stop.label }}</a></li>
          }
        </ul>
      }
    </section>
  `,
  styleUrl: './start-here.component.scss',
})
export class StartHere {
  readonly stops = input.required<readonly StartHereStop[]>();
  readonly dismissed = output<void>();

  protected readonly narrow = inject(ViewportService).isNarrow;
  protected readonly open = signal(false);
  private readonly document = inject(DOCUMENT);

  /** The app has no router anchor scrolling: a fragment stop brings its
   *  target into view and gives it focus itself. */
  protected follow(stop: StartHereStop): void {
    if (!stop.fragment) return;
    const target = this.document.getElementById(stop.fragment);
    target?.scrollIntoView?.({ block: 'start' });
    target?.focus({ preventScroll: true });
  }

  protected dismiss(): void {
    try {
      globalThis.sessionStorage.setItem(START_HERE_DISMISSED_KEY, '1');
    } catch {
      /* Blocked storage: it still hides for this page's life. */
    }
    this.dismissed.emit();
  }
}
```

Create `frontend/src/app/workspaces/dashboard/panels/start-here.component.scss`:

```scss
@use 'sb' as *;

/* v279 §2.4: one row from 1024 (the Dashboard budget allows 44px for it, in
   demo sessions only); below 1024 a 44px disclosure row, stops stacked. */
:host {
  display: block;
}
.start-here {
  border: 1px solid var(--border);
  border-radius: var(--radius-panel, 6px);
  background: var(--surface-raised);
}
.row {
  display: flex;
  align-items: center;
  gap: var(--space-6);
  min-height: 44px;
  padding: 0 var(--space-4) 0 var(--space-8);
}
.title {
  margin: 0;
  font-size: var(--text-body);
  font-weight: 600;
  white-space: nowrap;
}
.stops {
  display: flex;
  flex-wrap: nowrap;
  gap: var(--space-4);
  margin: 0;
  padding: 0;
  list-style: none;
  min-width: 0;
  overflow-x: auto;
}
a.stop {
  display: inline-flex;
  align-items: center;
  height: var(--control-h);
  padding: 0 var(--space-6);
  border: 1px solid var(--border-strong);
  border-radius: var(--chip-radius);
  color: var(--text);
  font-size: var(--text-control);
  text-decoration: none;
  white-space: nowrap;
}
a.stop:hover {
  border-color: var(--accent);
}
.dismiss {
  margin-left: auto;
  flex: none;
}
.disclosure {
  display: flex;
  flex: 1 1 auto;
  align-items: center;
  gap: var(--space-4);
  min-height: 44px;
  padding: 0;
  border: 0;
  background: none;
  color: var(--text);
  font: inherit;
  font-weight: 600;
  text-align: left;
}
.disclosure sb-icon {
  transition: transform var(--motion-fast, 120ms) ease;
}
.disclosure.open sb-icon {
  transform: rotate(90deg);
}
.stacked {
  flex-direction: column;
  gap: 0;
  padding: 0 var(--space-4) var(--space-4);
  overflow: visible;
}
.stacked a.stop {
  display: flex;
  min-height: 44px;
  height: auto;
  border: 0;
  border-top: 1px solid var(--border);
  border-radius: 0;
}
@include touch {
  .dismiss {
    min-width: 44px;
    min-height: 44px;
  }
}
```

Before keeping the token names, run `git grep -n "^  --border:\|^  --border-strong:\|^  --accent:\|^  --chip-radius:\|^  --control-h:\|^  --space-8:" frontend/src/styles/_tokens.scss`;
replace any token v277 renamed with the name that file defines (a fallback in `var(…, …)` is only for the two
optional ones shown). `styles/_motion.scss` owns the reduced-motion fallback for transitions.

- [ ] **Step 4: Run the spec to verify it passes**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/dashboard/panels/start-here.spec.ts`
Expected: PASS, 0 failed.

Run: `cd frontend && npx eslint src/app/workspaces/dashboard/panels` and `git grep -nP "\x08" -- frontend/src/app/workspaces/dashboard/panels`
Expected: no problems, and no stray backspace byte. The panel is not mounted yet; V279-22b mounts it and checks the
three widths.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/workspaces/dashboard/panels/start-here.ts \
  frontend/src/app/workspaces/dashboard/panels/start-here.component.scss \
  frontend/src/app/workspaces/dashboard/panels/start-here.spec.ts
git commit -m "feat(dashboard): Start here tour panel and its stops (V279-22)"
```

### Task V279-22b: Mount Start here on the Dashboard, demo sessions only

**Model:** sonnet — one conditional mount in an existing page slot, one focus hand-off, specs on the page's harness.

**Files:**
- Modify: `frontend/src/app/workspaces/dashboard/dashboard.ts`, `frontend/src/app/workspaces/dashboard/dashboard.spec.ts`

**Interfaces:**
- Consumes: `StartHere`, `startHereStops`, `startHereTradeIds`, `startHereDismissed`, `START_HERE_DISMISSED_KEY`,
  `POSITIONS_FRAGMENT` (V279-22); `SessionStore.isDemo()` (V279-12); V278-11's Dashboard (`<sb-page layout="aside">`,
  toolbar `sb-scope-presets page-toolbar`, an unused `[page-scope]` row, `sb-panel.positions-panel`); the page's own
  `recent` `TradesStore` rows (newest opened first, every status, today).
- Produces: nothing later tasks consume beyond the DOM V279-24 audits (`sb-page div.scope.slot > sb-start-here`,
  `sb-panel#open-positions`).

Who sees it, and the focus rule: see V279-22's behaviour list. The Dashboard mounts the panel only while
`isDemo()` and not dismissed, and owns the focus hand-off to `#open-positions` after Dismiss.

- [ ] **Step 1: Gate**

Run: `git grep -n "sb-scope-presets page-toolbar" frontend/src/app/workspaces/dashboard/dashboard.ts`,
`git grep -n "isDemo" frontend/src/app/stores/session.store.ts` and
`git grep -n "export class StartHere" frontend/src/app/workspaces/dashboard/panels/start-here.ts`
Expected: all three non-empty (V278-11, V279-12, V279-22 merged). Otherwise stop `BLOCKED:` with the output.

- [ ] **Step 2: Add the Dashboard specs**

In `frontend/src/app/workspaces/dashboard/dashboard.spec.ts`, let the shared sign-in carry a demo flag:

```ts
let role: Role = 'admin';
let demoSession = false;
beforeEach(() => { role = 'admin'; demoSession = false; });
function signInAs(as: Role): void {
  patchState(unprotected(TestBed.inject(SessionStore)), {
    status: 'authenticated', username: demoSession ? 'demo' : as === 'admin' ? 'admin' : 'viewer1', role: as,
    demo: demoSession, demoExpiresAt: demoSession ? '2026-12-21T18:00:00+00:00' : null,
  });
}
```

Import `START_HERE_DISMISSED_KEY` from `./panels/start-here` and append:

```ts
describe('Dashboard Start here (v279 §2.4)', () => {
  beforeEach(() => sessionStorage.removeItem(START_HERE_DISMISSED_KEY));
  const asDemo = () => { role = 'viewer'; demoSession = true; };
  const scope = (el: HTMLElement) => el.querySelector('sb-page div.scope.slot')!;

  it('shows the panel in the row under the toolbar in a demo session', async () => {
    asDemo();
    const el = (await loaded()).nativeElement as HTMLElement;
    expect([...scope(el).children].map((c) => c.tagName.toLowerCase())).toEqual(['sb-start-here']);
    expect(scope(el).matches(':empty')).toBe(false);
  });

  it.each([
    { who: 'the partner', as: 'admin' as Role },
    { who: 'a named viewer', as: 'viewer' as Role },
  ])('never shows to $who', async ({ as }) => {
    role = as;
    const el = (await loaded()).nativeElement as HTMLElement;
    expect(el.querySelector('sb-start-here')).toBeNull();
    expect(scope(el).children).toHaveLength(0);
  });

  it('stays hidden for the rest of the session once dismissed', async () => {
    asDemo();
    sessionStorage.setItem(START_HERE_DISMISSED_KEY, '1');
    const el = (await loaded()).nativeElement as HTMLElement;
    expect(el.querySelector('sb-start-here')).toBeNull();
  });

  it('sends "A trade" to the first open position', async () => {
    asDemo();
    const el = await loadedWithRows([
      tradeRow({ id: 'c1', status: 'CLOSED', closed_at: '2026-12-18T15:00:00+00:00' }),
      tradeRow({ id: 'a1', status: 'ACTIVE', status_label: 'ACTIVE', exit_price: null }),
    ]);
    const trade = [...el.querySelectorAll<HTMLAnchorElement>('sb-start-here a.stop')]
      .find((a) => a.textContent!.trim() === 'A trade')!;
    expect(trade.getAttribute('href')).toBe('/trades/a1');
  });

  it('unmounts on Dismiss and hands focus to the positions panel', async () => {
    asDemo();
    const fixture = await loaded();
    const el = fixture.nativeElement as HTMLElement;
    el.querySelector<HTMLButtonElement>('sb-start-here button.dismiss')!.click();
    fixture.detectChanges();
    await fixture.whenStable();
    expect(el.querySelector('sb-start-here')).toBeNull();
    expect(scope(el).children).toHaveLength(0);
    expect(document.activeElement).toBe(el.querySelector('sb-panel.positions-panel'));
    expect(el.querySelector('sb-panel.positions-panel')!.id).toBe('open-positions');
  });
});
```

`TestBed.createComponent` attaches the fixture's root to `document.body`, so `document.activeElement` sees the focus
hand-off.

- [ ] **Step 3: Run the spec to verify it fails**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/dashboard/dashboard.spec.ts`
Expected: FAIL — no `sb-start-here` in the demo session's scope row, and the positions panel has no id.

- [ ] **Step 4: Mount it on the Dashboard**

In `frontend/src/app/workspaces/dashboard/dashboard.ts`:

- Import `StartHere, startHereDismissed, startHereStops, startHereTradeIds, POSITIONS_FRAGMENT` from
  `./panels/start-here` and add `StartHere` to the component's `imports`.
- In the template, directly after V278-11's two toolbar elements (`sb-scope-presets page-toolbar`,
  `sb-overflow-menu page-actions`) and before the figures `sb-async page-kpis`:

```html
    <!-- v279 §2.4: a demo visitor's five-stop tour, in the row under the
         toolbar. The single root of this @if is projected by its page-scope
         attribute, so for the partner, a named viewer or a dismissed panel the
         scope row stays :empty and takes no space. -->
    @if (showStartHere()) {
      <sb-start-here page-scope [stops]="startHereLinks()" (dismissed)="onStartHereDismissed()" />
    }
```

- On the positions panel, add `id="open-positions" tabindex="-1"`:
  `<sb-panel #positionsPanel split-list class="positions-panel" id="open-positions" tabindex="-1" heading="Open positions" …>`.
- In the class, after `activity`:

```ts
  /** v279 §2.4: Start here, for a demo session that has not dismissed it. */
  private readonly startHereOpen = signal(!startHereDismissed());
  protected readonly showStartHere = computed(() => this.session.isDemo() && this.startHereOpen());
  protected readonly startHereLinks = computed(() => {
    const { firstOpenId, latestClosedId } = startHereTradeIds(this.recent.rows());
    return startHereStops(firstOpenId, latestClosedId);
  });
  private readonly pageHost = inject<ElementRef<HTMLElement>>(ElementRef);

  /** Dismissed: unmount it and give focus to the positions panel, never to a removed button. */
  protected onStartHereDismissed(): void {
    this.startHereOpen.set(false);
    this.pageHost.nativeElement.querySelector<HTMLElement>(`#${POSITIONS_FRAGMENT}`)?.focus({ preventScroll: true });
  }
```

If the class already injects `ElementRef` under another name, use that member instead of adding `pageHost`.

- Add one sentence to the `DASHBOARD_PANEL_ORDER` doc paragraph: "In a demo session a 44px Start here row (v279)
  sits under the toolbar, in the page's scope row; v278 §1.1's budget allows it there."

- [ ] **Step 5: Run the specs to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/dashboard/dashboard.spec.ts`
Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/workspace-consistency.spec.ts`
Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/async-coverage.spec.ts`
Expected: PASS, 0 failed; the two existing "scope bar" tests still find the scope row empty for the admin and the
viewer.

Run: `cd frontend && npx eslint src/app/workspaces/dashboard`
Expected: no problems.

- [ ] **Step 6: Check the three widths and the budget**

In a local demo session, with Playwright at 390×844, 768×1024, 1023×768, 1024×768, 1440×900 and 1920×1080, in both
themes: from 1024 the row is one line of five link buttons and Dismiss, 44px tall, with no sideways page scroll
(the stops scroll inside the row only if a long label forces it); at 1023 and below it is the closed "Start here ·
5 stops" row, 44px, and opened its five stops stack as 44px rows; Open positions scrolls to the positions panel and
focuses it; A trade opens the first open position; Dismiss hides the row and a reload keeps it hidden, a new browser
session shows it again. Run `node frontend/scripts/layout-audit.mjs --only /dashboard --widths 390,768,1440 --measure
primary-top` signed in as the admin: unchanged from V278-11. V279-24 measures the demo budget (324px at 1440×900).

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/workspaces/dashboard/dashboard.ts frontend/src/app/workspaces/dashboard/dashboard.spec.ts
git commit -m "feat(dashboard): show Start here to demo sessions under the toolbar (V279-22b)"
```

