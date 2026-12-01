# v257 — Analytics overview charts, part 3: day panel and its trades link

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v255-chart-visualizations-design.md](../specs/2026-11-26-v255-chart-visualizations-design.md) (§2.3 day panel)
**Index:** [2026-11-29-v257-analytics-overview-charts_0-index.md](2026-11-29-v257-analytics-overview-charts_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff (7, 9, 11–13) apply to every task here.

Tasks, in file order: V257-4 (panel), V257-4b (overview binding), V257-4c (trades list reads the window), after V257-3d. V257-5 to V257-5d (audit and release) are in `_3b-overview-audit-and-release.md`. The tree they start from has v252–v255 and V257-0..V257-3d in it.

Part-3 decisions (inside the ledger, filled from the code):

- **The day panel is an `sb-drawer`**: a bottom sheet below 640, 85vw to 1023, 480px above. Inline under the grid fails on a phone, where a year of weeks is about 2,400px tall and the latest week is at its top: the panel would open off screen. The split detail fails because it would shrink a page of charts beside three lines of trades, and its selection model belongs to a list. The drawer brings Escape, the 44px Close, the swipe, the focus trap and V254-18's open-state probe. No stepper: the spec asks for none.
- **The panel element sits after the `@if` chain of `.daily-panel`, not inside its `dailyHeader()` branch** (Handoff 13 and V257-3d said inside). A refetch error or an empty answer removes that branch; a dialog removed while open never reports `closed`, and the stale date would reopen it on the next answer. Same reason as V257-1d's fullscreen.
- **`trades.ts` has to read the window too.** Its constructor effect rebuilds the whole query from its own inputs after the resolver ran, so a window read only by `queryFor` would be gone on the next reload (a live event, Retry, a row action) and the list would widen without a word.

# Phase 3 — Day panel

### Task V257-4: The day panel and its "Show these trades" link

**Model:** sonnet — one presentational component in an existing drawer; content, copy and link are decided below.

Split at 20 KB: V257-4b binds the panel on the overview, V257-4c makes the trades list read the link's window. Until V257-4c lands, the link opens a closed list that is not narrowed to the day; the three merge together.

**Files:**
- Create: `frontend/src/app/ui/daily-r-day-panel.ts`
- Create: `frontend/src/app/ui/daily-r-day-panel.component.scss`
- Create: `frontend/src/app/ui/daily-r-day-panel.spec.ts`

**Interfaces:**
- Consumes: V255-4 `DailyRDay`, `signedR(r, digits)`, `R_BASIS_LABEL`; V257-3 `dayLabel`, `tradesText`; `Drawer` (`ui/layout.ts`: `open`, `heading`, output `closed` after the native close).
- Produces: `DailyRDayPanel` (`sb-daily-r-day-panel`): input `day: DailyRDay | null`, output `closed: void`; `dayTradesQuery(date: string): {status: 'closed'; closed_from: string; closed_to: string}`; DOM `sb-daily-r-day-panel dialog[open]`, `ul.trades > li`, `.note`, `a.show`.

Rules (spec §2.3; Handoff 7):

- The rows are the payload's `trades`, so the panel always matches the heatmap's scope and nothing is fetched.
- The link is the UTC day; the trades list does not carry the analytics scope, and the panel says `Trades list shows every close that day`.
- The link is a plain `routerLink` push, so Back returns to the overview.

- [ ] **Step 1: Write the failing panel test**

Create `frontend/src/app/ui/daily-r-day-panel.spec.ts`:

```ts
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { DailyRDay } from '../api/models';
import { installDialogPolyfill } from '../testing/dialog-polyfill';
import { DailyRDayPanel, dayTradesQuery } from './daily-r-day-panel';
import { provideMotion } from './motion/motion.service';
import { componentCss, ruleBody } from './testing/component-css';

const trade = (trade_id: string, ticker: string, strategy: string, r: number) => ({ trade_id, ticker, strategy, r });
const DAY: DailyRDay = {
  date: '2026-11-20', r: 2.4, n: 3,
  trades: [trade('a', 'AAPL', 'RSI', 3.1), trade('b', 'MSFT', 'Support/Resistance', -1), trade('c', 'SPY', 'Fibonacci', 0.3)],
};
const flat = (node: Element) => node.textContent!.replace(/\s+/g, ' ').trim();

function mount(day: DailyRDay | null = DAY) {
  const fixture = TestBed.createComponent(DailyRDayPanel);
  fixture.componentRef.setInput('day', day);
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  const closed = vi.fn();
  fixture.componentInstance.closed.subscribe(closed);
  return { fixture, el, closed, dialog: el.querySelector('dialog') as HTMLDialogElement };
}

beforeEach(() => {
  installDialogPolyfill();
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), provideRouter([]), provideMotion(false)] });
});

describe('dayTradesQuery (Handoff 7)', () => {
  it('is the UTC day, half open', () => {
    expect(dayTradesQuery('2026-11-20')).toEqual({
      status: 'closed', closed_from: '2026-11-20T00:00:00+00:00', closed_to: '2026-11-21T00:00:00+00:00',
    });
  });

  it('crosses a month, a year, a leap day and both clock changes', () => {
    const next = (date: string) => dayTradesQuery(date).closed_to.slice(0, 10);
    expect(['2026-11-30', '2026-12-31', '2028-02-28', '2028-02-29', '2026-03-29', '2026-10-25'].map(next))
      .toEqual(['2026-12-01', '2027-01-01', '2028-02-29', '2028-03-01', '2026-03-30', '2026-10-26']);
  });
});

describe('sb-daily-r-day-panel (v255 §2.3)', () => {
  it('is closed without a day', () => {
    const { el, dialog } = mount(null);
    expect(dialog.open).toBe(false);
    expect(el.querySelector('ul.trades, a.show')).toBeNull();
  });

  it('opens on a day with its date, its R, its count and the basis', () => {
    const { el, dialog } = mount();
    expect(dialog.open).toBe(true);
    expect(flat(el.querySelector('h2')!)).toBe('Fri 20 Nov');
    expect(flat(el.querySelector('.figures')!)).toBe('+2.4R 3 trades');
    expect(el.querySelector('.basis')!.textContent).toContain('realised, before tax; gross of fees');
  });

  it('lists the trades of the payload in order with a signed R each', () => {
    expect([...mount().el.querySelectorAll('ul.trades > li')].map(flat))
      .toEqual(['AAPL RSI +3.10R', 'MSFT Support/Resistance −1.00R', 'SPY Fibonacci +0.30R']);
  });

  it('says one trade, a flat day, and a day without a trade list', () => {
    const one = mount({ ...DAY, r: 0, n: 1, trades: [trade('a', 'AAPL', 'RSI', 0)] }).el;
    expect(flat(one.querySelector('.figures')!)).toBe('0.0R 1 trade');
    const none = mount({ ...DAY, trades: [] }).el;
    expect(none.querySelector('ul.trades')).toBeNull();
    expect(none.querySelector('.none')!.textContent).toContain('No trade list for this day');
    expect(none.querySelector('a.show')).not.toBeNull();
  });

  it('keeps two rows of one trade id apart', () => {
    const twice = { ...DAY, n: 2, trades: [DAY.trades[0], DAY.trades[0]] };
    expect(mount(twice).el.querySelectorAll('ul.trades > li')).toHaveLength(2);
  });

  it('links to the day in the trades list and says the list is wider than the panel', () => {
    const { el } = mount();
    expect(el.querySelector('.note')!.textContent).toContain('Trades list shows every close that day');
    const link = el.querySelector<HTMLAnchorElement>('a.show')!;
    expect(flat(link)).toBe('Show these trades');
    expect(link.getAttribute('aria-describedby')).toBe(el.querySelector('.note')!.id);
    const url = new URL(link.getAttribute('href')!, 'http://x');
    expect(url.pathname).toBe('/trades');
    expect(Object.fromEntries(url.searchParams)).toEqual(dayTradesQuery('2026-11-20'));
    expect(link.getAttribute('href')).toContain('%2B00:00');
  });

  it('pushes the list on the history, so Back returns to the overview', () => {
    const { el } = mount();
    const go = vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
    el.querySelector<HTMLAnchorElement>('a.show')!.click();
    expect(go).toHaveBeenCalledOnce();
    expect(go.mock.calls[0][1]?.replaceUrl ?? false).toBe(false);
    expect(go.mock.calls[0][1]?.skipLocationChange ?? false).toBe(false);
  });

  it('reports a close from its button and from Escape', () => {
    const first = mount();
    first.el.querySelector<HTMLButtonElement>('button.close')!.click();
    expect([first.dialog.open, first.closed.mock.calls.length]).toEqual([false, 1]);
    const second = mount();
    second.dialog.dispatchEvent(new Event('cancel', { cancelable: true }));
    expect([second.dialog.open, second.closed.mock.calls.length]).toEqual([false, 1]);
  });

  it('follows its day, and closes when the day goes', () => {
    const { fixture, el, dialog } = mount();
    fixture.componentRef.setInput('day', { ...DAY, r: -1, n: 1, trades: [DAY.trades[1]] });
    fixture.detectChanges();
    expect(dialog.open).toBe(true);
    expect(el.querySelectorAll('ul.trades > li')).toHaveLength(1);
    fixture.componentRef.setInput('day', null);
    fixture.detectChanges();
    expect(dialog.open).toBe(false);
  });

  it('takes no room in the panel while closed, wraps long names, and gives the link a touch target', () => {
    const css = componentCss('app/ui/daily-r-day-panel.ts');
    expect(ruleBody(css, ':host')).toContain('display: contents;');
    expect(css).toMatch(/sb-drawer[^{]*\{\s*display: contents;/);
    expect(ruleBody(css, 'li')).toContain('grid-template-columns: auto minmax(0, 1fr) auto;');
    expect(ruleBody(css, '.strategy')).toContain('overflow-wrap: anywhere;');
    expect(ruleBody(css, '.show')).toContain('min-height: var(--hit-min);');
  });
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/daily-r-day-panel.spec.ts`
Expected: FAIL — `./daily-r-day-panel` does not exist.

- [ ] **Step 2: Implement the panel**

Create `frontend/src/app/ui/daily-r-day-panel.ts`:

```ts
import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';
import { RouterLink } from '@angular/router';

import { DailyRDay } from '../api/models';
import { R_BASIS_LABEL, signedR } from './chart/aggregate-caption';
import { dayLabel, tradesText } from './daily-r-grid';
import { Drawer } from './layout';

const DAY_MS = 86_400_000;
let nextId = 0;

/** The trades list for one UTC close day, half open (Handoff 7): the same
 *  slice of `closed_at` the server groups the heatmap by. */
export function dayTradesQuery(date: string): { status: 'closed'; closed_from: string; closed_to: string } {
  const next = new Date(Date.parse(`${date}T00:00:00Z`) + DAY_MS).toISOString().slice(0, 10);
  return { status: 'closed', closed_from: `${date}T00:00:00+00:00`, closed_to: `${next}T00:00:00+00:00` };
}

/**
 * v255 §2.3 -- the trades behind one heatmap day, from the heatmap's own
 * payload, so the two cannot disagree about the scope. A drawer: on a phone
 * the grid is taller than the screen and an inline panel would open off it.
 */
@Component({
  selector: 'sb-daily-r-day-panel',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Drawer, RouterLink],
  styleUrl: './daily-r-day-panel.component.scss',
  template: `
    <sb-drawer [open]="day() !== null" [heading]="heading()" (closed)="closed.emit()">
      @if (day(); as d) {
        <p class="figures"><span class="num" [class.pos]="d.r > 0" [class.neg]="d.r < 0">{{ rText(d.r, 1) }}</span>{{ ' ' }}<span>{{ count(d.n) }}</span></p>
        <p class="basis">{{ basis }} · by close day (UTC)</p>
        @if (d.trades.length) {
          <ul class="trades">
            @for (t of d.trades; track $index) {
              <li><span class="ticker">{{ t.ticker }}</span>{{ ' ' }}<span class="strategy">{{ t.strategy }}</span>{{ ' ' }}<span class="r num" [class.pos]="t.r > 0" [class.neg]="t.r < 0">{{ rText(t.r, 2) }}</span></li>
            }
          </ul>
        } @else {
          <p class="none">No trade list for this day.</p>
        }
        <a class="show" routerLink="/trades" [queryParams]="query()" [attr.aria-describedby]="noteId">Show these trades</a>
        <p class="note" [id]="noteId">Trades list shows every close that day, whatever the scope of this page.</p>
      }
    </sb-drawer>
  `,
})
export class DailyRDayPanel {
  readonly day = input.required<DailyRDay | null>();
  /** After the drawer closed, however it closed. */
  readonly closed = output<void>();

  protected readonly noteId = `sb-daily-r-day-note-${nextId++}`;
  protected readonly basis = R_BASIS_LABEL;
  protected readonly rText = signedR;
  protected readonly count = tradesText;
  protected readonly heading = computed(() => {
    const day = this.day();
    return day ? dayLabel(day.date) : '';
  });
  protected readonly query = computed(() => {
    const day = this.day();
    return day ? dayTradesQuery(day.date) : null;
  });
}
```

Create `frontend/src/app/ui/daily-r-day-panel.component.scss`:

```scss
@use 'sb' as *;

/* No box of its own: closed, it must not take a gap in the overview's panel. */
:host { display: contents; }
sb-drawer { display: contents; }

p { margin: 0; }

.figures { display: flex; flex-wrap: wrap; align-items: baseline; gap: var(--space-8); font-size: var(--text-subhead); }
.basis, .note, .none { color: var(--text-muted); font-size: var(--text-table); overflow-wrap: anywhere; }
.pos { color: var(--pos); }
.neg { color: var(--neg); }

.trades { margin: var(--space-14) 0; padding: 0; list-style: none; }

li {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: baseline;
  gap: var(--space-10);
  padding: var(--space-8) 0;
  border-bottom: 1px solid var(--border);
  font-size: var(--text-table);
}

.ticker { font-weight: 600; }
.strategy { color: var(--text-secondary); overflow-wrap: anywhere; }

.show { display: inline-flex; align-items: center; min-height: var(--hit-min); color: var(--accent); }
.show:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
```

Run the spec again. Expected: PASS, 0 failed.

- [ ] **Step 3: Run the task's specs**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/daily-r-day-panel.spec.ts --include src/app/ui/layout.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/radius.spec.ts --include src/app/ui/spacing.spec.ts --include src/app/ui/hit-area.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/scss-foundation.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/app/ui/daily-r-day-panel.ts frontend/src/app/ui/daily-r-day-panel.component.scss frontend/src/app/ui/daily-r-day-panel.spec.ts
git commit -m "feat(ui): sb-daily-r-day-panel -- one close day's trades in a drawer (V257-4)"
```

### Task V257-4b: A heatmap day opens its panel and gets the focus back

**Model:** sonnet — binding two finished components in one tab; lifecycle and focus are decided below.

Split from V257-4 at 20 KB.

**Files:**
- Modify: `frontend/src/app/workspaces/analytics/tabs/overview.ts`
- Modify: `frontend/src/app/workspaces/analytics/tabs/overview.spec.ts`

**Interfaces:**
- Consumes: V257-4 `DailyRDayPanel`; V257-3b/3c `DailyRHeatmap` (`daySelected`, `button.day[data-date]`, one `tabindex="0"`); V257-3d `.daily-panel` and its `describe('OverviewTab daily R (v255 §2.3)')` (`panel()`, `payload()`, `DAYS`, `EMPTY`).
- Produces: `OverviewTab` protected `openDay: Signal<DailyRDay | null>`, `openDayPanel(day)`, `closeDayPanel()`; `sb-daily-r-day-panel` as the last child of `.daily-panel`.

Rules (spec §2.3):

- A refetch that keeps the day updates the open panel; one that drops it, fails or empties closes it for good (it never reopens by itself).
- Closing returns the focus to that day's button; when the day is gone, to the heatmap's one tab stop.
- The panel element sits after the state branches (part decision), so it lives through an error or an empty answer and can close itself.

- [ ] **Step 1: Write the failing overview tests**

Append inside `describe('OverviewTab daily R (v255 §2.3)', …)` in `overview.spec.ts` (V257-1d already calls `installDialogPolyfill()`; `panel()` returns `.daily-panel`, which holds the day panel's element; TestBed attaches the fixture to the document, so focus is real), importing `provideMotion` from `'../../../ui/motion/motion.service'`:

```ts
  const dayDialog = (el: HTMLElement) => el.querySelector('sb-daily-r-day-panel dialog') as HTMLDialogElement;
  function openDay(over: Record<string, unknown> = {}) {
    TestBed.configureTestingModule({ providers: [provideMotion(false)] }); // the drawer closes at once
    const { fixture, el } = panel(over);
    const button = el.querySelector<HTMLButtonElement>('button.day')!;
    button.focus();
    button.click();
    fixture.detectChanges();
    return { fixture, el, button };
  }

  it('opens the panel of the activated day, and only then', () => {
    expect(dayDialog(panel().el).open).toBe(false);
    TestBed.resetTestingModule();
    const { el } = openDay();
    expect(dayDialog(el).open).toBe(true);
    expect(dayDialog(el).querySelector('h2')!.textContent!.trim()).toBe('Wed 18 Nov');
    expect(dayDialog(el).querySelectorAll('ul.trades > li')).toHaveLength(1);
  });

  it('closes from the button and from Escape, and gives the focus back to that day', () => {
    const ways = [
      (d: HTMLDialogElement) => d.querySelector<HTMLButtonElement>('button.close')!.click(),
      (d: HTMLDialogElement) => d.dispatchEvent(new Event('cancel', { cancelable: true })),
    ];
    for (const close of ways) {
      TestBed.resetTestingModule();
      const { fixture, el, button } = openDay();
      close(dayDialog(el));
      fixture.detectChanges();
      expect(dayDialog(el).open).toBe(false);
      expect(document.activeElement).toBe(button);
    }
  });

  it('updates an open panel when the scope keeps its day', () => {
    const dailyR = signal<unknown>(payload());
    const { fixture, el } = openDay({ dailyR });
    const first = DAYS[0].trades[0];
    dailyR.set(payload({ days: [{ ...DAYS[0], r: -3, n: 2, trades: [first, first] }, DAYS[1]] }));
    fixture.detectChanges();
    expect(dayDialog(el).open).toBe(true);
    expect(dayDialog(el).textContent).toContain('−3.0R');
    expect(dayDialog(el).querySelectorAll('ul.trades > li')).toHaveLength(2);
  });

  it('closes when the scope drops its day, focuses the tab stop, and stays closed when the day returns', () => {
    const dailyR = signal<unknown>(payload());
    const { fixture, el } = openDay({ dailyR });
    dailyR.set(payload({ days: [DAYS[1]] }));
    fixture.detectChanges();
    expect(dayDialog(el).open).toBe(false);
    expect(document.activeElement).toBe(el.querySelector('button.day[tabindex="0"]'));
    dailyR.set(payload());
    fixture.detectChanges();
    expect(dayDialog(el).open).toBe(false);
  });

  it('closes for good on an error, an empty scope and a lost payload', () => {
    for (const lose of ['error', 'empty', 'null'] as const) {
      TestBed.resetTestingModule();
      const dailyR = signal<unknown>(payload());
      const dailyRError = signal<string | null>(null);
      const { fixture, el } = openDay({ dailyR, dailyRError });
      if (lose === 'error') dailyRError.set('boom');
      else dailyR.set(lose === 'empty' ? EMPTY : null);
      fixture.detectChanges();
      expect(dayDialog(el).open, lose).toBe(false);
      dailyRError.set(null);
      dailyR.set(payload());
      fixture.detectChanges();
      expect(dayDialog(el).open, lose).toBe(false);
    }
  });

  it('opens again on the same day after a close', () => {
    const { fixture, el, button } = openDay();
    dayDialog(el).close();
    fixture.detectChanges();
    button.click();
    fixture.detectChanges();
    expect(dayDialog(el).open).toBe(true);
  });
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/tabs/overview.spec.ts`
Expected: FAIL — no `sb-daily-r-day-panel` on the overview.

- [ ] **Step 2: Bind the panel**

In `frontend/src/app/workspaces/analytics/tabs/overview.ts`:

1. Add `ElementRef`, `Injector`, `afterNextRender`, `linkedSignal` and `untracked` to the `@angular/core` import (skip a name already there), `DailyRDay` to the `api/models` import, `import { DailyRDayPanel } from '../../../ui/daily-r-day-panel';`, and `DailyRDayPanel` to `imports`.
2. `<sb-daily-r-heatmap … />` gains `(daySelected)="openDayPanel($event)"`. Directly after the closing brace of the `.daily-panel` `@if` chain (a sibling of the branches, inside the `sb-panel`):

```html
        <sb-daily-r-day-panel [day]="openDay()" (closed)="closeDayPanel()" />
```

3. Above the component `const NO_DAYS: readonly DailyRDay[] = [];`, and in the class below `dailyHint`:

```ts
  private readonly hostElement = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly injector = inject(Injector);
  /** v255 §2.3: the day whose panel is open. Forgotten as soon as the days on
   *  screen no longer hold it, so a later answer cannot reopen it. */
  private readonly openDate = linkedSignal<readonly DailyRDay[], string | null>({
    source: () => (this.store.dailyRError() ? NO_DAYS : this.store.dailyR()?.days ?? NO_DAYS),
    computation: (days, previous) => (days.some((d) => d.date === previous?.value) ? previous!.value : null),
  });
  protected readonly openDay = computed(() => {
    const date = this.openDate();
    return this.store.dailyR()?.days.find((d) => d.date === date) ?? null;
  });
  /** Where the focus goes back to; outlives `openDate`. */
  private openedFrom = '';

  protected openDayPanel(day: DailyRDay): void {
    this.openedFrom = day.date;
    this.openDate.set(day.date);
  }

  /** After the render that closes the drawer: its focus trap restores whatever
   *  had the focus when it was built, which may be the dialog itself. */
  protected closeDayPanel(): void {
    untracked(() => {
      this.openDate.set(null);
      afterNextRender(() => this.focusDay(this.openedFrom), { injector: this.injector });
    });
  }

  private focusDay(date: string): void {
    const days = [...this.hostElement.nativeElement.querySelectorAll<HTMLButtonElement>('.daily-panel button.day')];
    (days.find((b) => b.dataset['date'] === date) ?? days.find((b) => b.tabIndex === 0))?.focus();
  }
```

(`openDay()` is read by the always-present panel element, which is what makes `openDate` see every intermediate answer; inside the branch it would not be read while the branch is gone.)

- [ ] **Step 3: Run the task's specs**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/tabs/overview.spec.ts --include src/app/workspaces/analytics/tabs/overview-label-basis.spec.ts --include src/app/workspaces/analytics/analytics.spec.ts --include src/app/ui/daily-r-day-panel.spec.ts --include src/app/ui/daily-r-heatmap.spec.ts --include src/app/workspaces/workspace-consistency.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/app/workspaces/analytics/tabs/overview.ts frontend/src/app/workspaces/analytics/tabs/overview.spec.ts
git commit -m "feat(ui): a heatmap day opens its panel and gets the focus back (V257-4b)"
```

### Task V257-4c: The trades list reads the close window, and says when it cannot

**Model:** sonnet — URL parsing with a fixed rule table, one query builder, one notice; no design left open.

Split from V257-4 at 20 KB.

**Files:**
- Create: `frontend/src/app/workspaces/trades/closed-window.ts`
- Create: `frontend/src/app/workspaces/trades/closed-window.spec.ts`
- Modify: `frontend/src/app/workspaces/trades/trades.routes.ts`
- Modify: `frontend/src/app/workspaces/trades/trades.routes.spec.ts`
- Modify: `frontend/src/app/workspaces/trades/trades.ts`
- Modify (created by V252): `frontend/src/app/workspaces/trades/trades.component.scss`
- Modify: `frontend/src/app/workspaces/trades/trades.spec.ts`
- Modify: `frontend/src/app/stores/trades.store.ts`
- Modify: `frontend/src/app/stores/trades.store.spec.ts`

**Interfaces:**
- Consumes: `TradeQuery.closedFrom`/`closedTo` and `ApiClient.trades`, which maps them to `closed_from`/`closed_to` (v181, unchanged); the server's `parse_closed_window`, which answers 400 for a lone, naive, unreadable or reversed bound; V257-4 `dayTradesQuery`.
- Produces: `readClosedWindow(from: RawParam, to: RawParam): ClosedWindow`, `closedWindowQuery(w: ClosedWindow): Pick<TradeQuery, 'closedFrom' | 'closedTo'>`, `closedWindowLabel(w: ClosedWindow): string | null`, `CLOSED_WINDOW_INVALID`; `queryFor` and the `Trades` page read `closed_from`/`closed_to` by the same rule; DOM `.close-window`, `.close-window button` (V257-5b reads it).

Rules:

| URL | Read as | List |
|---|---|---|
| neither bound, or both empty (the app's "no filter") | none | unnarrowed |
| both, each an ISO instant with an offset or `Z`, in order | the window | narrowed |
| one bound only, a repeated bound, no offset, unreadable, reversed | refused | an error, never rows |

A refused window is **sent as an unreadable pair**, so the server refuses it too (400), a live event, Retry or row action cannot load the wide list, and the page shows its own sentence in place of any rows still on screen. Dropping the bounds would show every closed trade under a link that promised one day. `status=closed` (the link's spelling) marks the `Closed` chip; the server compares it without case.

- [ ] **Step 1: Write the failing rule test**

Create `frontend/src/app/workspaces/trades/closed-window.spec.ts`:

```ts
import { describe, expect, it } from 'vitest';

import { dayTradesQuery } from '../../ui/daily-r-day-panel';
import { closedWindowLabel, closedWindowQuery, readClosedWindow } from './closed-window';

const A = '2026-11-20T00:00:00+00:00';
const B = '2026-11-21T00:00:00+00:00';

describe('readClosedWindow', () => {
  it('reads no bounds, null bounds and empty bounds as no window', () => {
    const none = [[undefined, undefined], [null, null], ['', ''], [[], []], ['', undefined]] as const;
    for (const [from, to] of none) expect(readClosedWindow(from, to)).toEqual({ kind: 'none' });
  });

  it('reads the link of the day panel', () => {
    const link = dayTradesQuery('2026-11-20');
    expect(readClosedWindow(link.closed_from, link.closed_to)).toEqual({ kind: 'window', from: A, to: B });
    expect(readClosedWindow([A], [B])).toEqual({ kind: 'window', from: A, to: B });
  });

  it('accepts Z, other offsets, seconds fractions and an empty window', () => {
    for (const [from, to] of [
      ['2026-11-20T00:00:00Z', '2026-11-21T00:00:00Z'], ['2026-11-20T00:00-05:00', '2026-11-20T06:00Z'],
      ['2026-11-20T00:00:00.000Z', '2026-11-20T00:00:00.000Z'],
    ]) expect(readClosedWindow(from, to).kind, `${from} ${to}`).toBe('window');
  });

  it('refuses one bound, a repeated bound, a naive, unreadable or reversed one', () => {
    const bad = [
      [A, undefined], [undefined, B], [A, ''], [[A, A], [B]], [A, [B, B]],
      ['2026-11-20T00:00:00', B], ['2026-11-20', '2026-11-21'], ['2026-11-20T00:00:00 00:00', B],
      ['yesterday', B], [A, '2026-13-41T00:00:00Z'], [B, A], [' ', ' '],
    ] as const;
    for (const [from, to] of bad) expect(readClosedWindow(from, to), `${from} ${to}`).toEqual({ kind: 'invalid' });
  });
});

describe('closedWindowQuery', () => {
  it('adds nothing, the two bounds, or a pair the server refuses', () => {
    expect(closedWindowQuery({ kind: 'none' })).toEqual({});
    expect(closedWindowQuery({ kind: 'window', from: A, to: B })).toEqual({ closedFrom: A, closedTo: B });
    expect(closedWindowQuery({ kind: 'invalid' })).toEqual({ closedFrom: 'invalid', closedTo: 'invalid' });
  });
});

describe('closedWindowLabel', () => {
  it('names one UTC day, however its offset is written', () => {
    const label = (from: string, to: string) => closedWindowLabel({ kind: 'window', from, to });
    expect(label(A, B)).toBe('Closed on 20 Nov 2026 (UTC)');
    expect(label('2026-11-20T01:00:00+01:00', '2026-11-21T00:00:00Z')).toBe('Closed on 20 Nov 2026 (UTC)');
  });

  it('names any other window by both ends, and nothing without one', () => {
    expect(closedWindowLabel({ kind: 'window', from: A, to: '2026-11-21T13:30:00Z' }))
      .toBe('Closed from 20 Nov 2026, 00:00 to 21 Nov 2026, 13:30 (UTC)');
    expect(closedWindowLabel({ kind: 'none' })).toBeNull();
    expect(closedWindowLabel({ kind: 'invalid' })).toBeNull();
  });
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/trades/closed-window.spec.ts`
Expected: FAIL — `./closed-window` does not exist.

- [ ] **Step 2: Implement the rule**

Create `frontend/src/app/workspaces/trades/closed-window.ts`:

```ts
import { TradeQuery } from '../../api/models';

/** A query parameter as the router hands it over: repeated ones are a list. */
export type RawParam = string | readonly string[] | null | undefined;

export type ClosedWindow = { kind: 'none' } | { kind: 'invalid' } | { kind: 'window'; from: string; to: string };

export const CLOSED_WINDOW_INVALID =
  'The close window in this link is not readable, so no trades are listed. Remove it to see the list.';

/** An instant with its offset, as the server's `parse_closed_window` wants it. */
const INSTANT = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2})$/;
/** Neither bound is an instant, so the server answers 400 and lists nothing. */
const REFUSED = { closedFrom: 'invalid', closedTo: 'invalid' } as const;
const DAY_MS = 86_400_000;

/** One parameter's values; empty ones are the app's "no filter". */
const given = (raw: RawParam): readonly string[] =>
  (typeof raw === 'string' ? [raw] : raw ?? []).filter((value) => value !== '');

const isInstant = (value: string): boolean => INSTANT.test(value) && !Number.isNaN(Date.parse(value));

/** v257: both bounds or neither. Anything else is refused, never ignored: a
 *  link that promised one day must not open the whole list. */
export function readClosedWindow(fromRaw: RawParam, toRaw: RawParam): ClosedWindow {
  const [from, to] = [given(fromRaw), given(toRaw)];
  if (from.length === 0 && to.length === 0) return { kind: 'none' };
  if (from.length !== 1 || to.length !== 1) return { kind: 'invalid' };
  if (!isInstant(from[0]) || !isInstant(to[0])) return { kind: 'invalid' };
  if (Date.parse(from[0]) > Date.parse(to[0])) return { kind: 'invalid' };
  return { kind: 'window', from: from[0], to: to[0] };
}

export function closedWindowQuery(window: ClosedWindow): Pick<TradeQuery, 'closedFrom' | 'closedTo'> {
  if (window.kind === 'none') return {};
  return window.kind === 'invalid' ? { ...REFUSED } : { closedFrom: window.from, closedTo: window.to };
}

const DATE = new Intl.DateTimeFormat('en-GB', { timeZone: 'UTC', day: 'numeric', month: 'short', year: 'numeric' });
const TIME = new Intl.DateTimeFormat('en-GB', { timeZone: 'UTC', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
const stamp = (ms: number): string => `${DATE.format(ms)}, ${TIME.format(ms)}`;

/** What the notice above the table says; null when there is no window. */
export function closedWindowLabel(window: ClosedWindow): string | null {
  if (window.kind !== 'window') return null;
  const [from, to] = [Date.parse(window.from), Date.parse(window.to)];
  if (from % DAY_MS === 0 && to - from === DAY_MS) return `Closed on ${DATE.format(from)} (UTC)`;
  return `Closed from ${stamp(from)} to ${stamp(to)} (UTC)`;
}
```

Run the spec again. Expected: PASS, 0 failed.

- [ ] **Step 3: Write the failing route, page and store tests**

`trades.routes.spec.ts`: the `snapshot` helper's parameter type becomes `Record<string, string | string[]>` (`convertToParamMap` takes both). Append inside `describe('queryFor', …)`:

```ts
  const from = '2026-11-20T00:00:00+00:00';
  const to = '2026-11-21T00:00:00+00:00';

  it('reads the close window, both bounds or neither (v257)', () => {
    expect(queryFor(snapshot({ status: 'closed', closed_from: from, closed_to: to }), 10))
      .toMatchObject({ status: 'closed', closedFrom: from, closedTo: to });
    expect(queryFor(snapshot({}), 10)).not.toHaveProperty('closedFrom');
    expect(queryFor(snapshot({ closed_from: '', closed_to: '' }), 10)).not.toHaveProperty('closedTo');
  });

  it('never widens the list for a window it cannot read', () => {
    const bad: Record<string, string | string[]>[] = [
      { closed_from: from }, { closed_to: to }, { closed_from: to, closed_to: from },
      { closed_from: '2026-11-20', closed_to: '2026-11-21' }, { closed_from: [from, from], closed_to: to },
    ];
    for (const params of bad) {
      expect(queryFor(snapshot(params), 10), JSON.stringify(params)).toMatchObject({ closedFrom: 'invalid', closedTo: 'invalid' });
    }
  });
```

and inside `describe('the Trades route resolver', …)`:

```ts
  it('sends the window of a day link, offset intact', () => {
    const from = '2026-11-20T00:00:00+00:00';
    const params = resolveWith({} as Preferences, { status: 'closed', closed_from: from, closed_to: '2026-11-21T00:00:00+00:00' })
      .request.params;
    expect(params.get('closed_from')).toBe(from);
    expect(params.toString()).toContain('closed_from=2026-11-20T00:00:00%2B00:00');
  });

  it('sends a refused pair for half a window, so the server refuses it too', () => {
    const params = resolveWith({} as Preferences, { closed_from: '2026-11-20T00:00:00+00:00' }).request.params;
    expect([params.get('closed_from'), params.get('closed_to')]).toEqual(['invalid', 'invalid']);
  });
```

`trades.store.spec.ts`, below `counts the range as one active filter, not two`:

```ts
  it('counts the close window as one active filter, not two (v257)', () => {
    store.setQuery({ page: 1, per_page: 25, status: 'closed', closedFrom: 'a', closedTo: 'b' });
    expect(store.activeFilterCount()).toBe(2);
    store.setQuery({ page: 1, per_page: 25, closedFrom: null, closedTo: null });
    expect(store.activeFilterCount()).toBe(0);
  });
```

`trades.spec.ts`: import `CLOSED_WINDOW_INVALID` from `'./closed-window'` and append:

```ts
describe('Trades — the close window of a day link (v257)', () => {
  const from = '2026-11-20T00:00:00+00:00';
  const to = '2026-11-21T00:00:00+00:00';
  function withWindow(inputs: Record<string, unknown>, total = 1) {
    const fixture = render({ total, page: 1, perPage: 10 });
    for (const [key, value] of Object.entries(inputs)) fixture.componentRef.setInput(key, value);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    return { fixture, el, note: () => el.querySelector('[page-scope] .close-window'), store: TestBed.inject(TradesStore) };
  }

  it('keeps the window in the query its own effect rebuilds, so a reload stays narrowed', () => {
    const { store } = withWindow({ status: 'closed', closed_from: from, closed_to: to });
    expect(store.query()).toMatchObject({ status: 'closed', closedFrom: from, closedTo: to });
  });

  it('says which day is listed', () => {
    const { note } = withWindow({ closed_from: from, closed_to: to });
    expect(note()!.textContent).toContain('Closed on 20 Nov 2026 (UTC)');
    expect(note()!.getAttribute('role')).toBe('note');
  });

  it('shows nothing about a window when there is none', () => {
    const { note, store } = withWindow({ status: 'closed' });
    expect(note()).toBeNull();
    expect(store.query().closedFrom).toBeUndefined();
  });

  it('refuses half a window: the sentence instead of the rows, and a query the server refuses', () => {
    const { el, note, store } = withWindow({ closed_from: from });
    expect(store.query()).toMatchObject({ closedFrom: 'invalid', closedTo: 'invalid' });
    expect(el.querySelector('[page-primary] sb-data-table')).toBeNull();
    expect(el.querySelector('[page-primary] .failed')!.textContent).toContain(CLOSED_WINDOW_INVALID);
    expect(note()!.querySelector('button')!.textContent!.trim()).toBe('Remove');
  });

  it('refuses a repeated bound, which the router hands over as a list', () => {
    expect(withWindow({ closed_from: [from, from], closed_to: to }).store.query()).toMatchObject({ closedFrom: 'invalid' });
  });

  it('removes only the window, and Clear all takes it with the rest', () => {
    const { fixture, el, note } = withWindow({ closed_from: from, closed_to: to });
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    note()!.querySelector<HTMLButtonElement>('button')!.click();
    expect(navigate.mock.lastCall).toEqual([[], {
      queryParams: { closed_from: null, closed_to: null, page: null }, queryParamsHandling: 'merge',
    }]);
    fixture.detectChanges();
    el.querySelector<HTMLButtonElement>('sb-filter-bar .summary button')!.click();
    expect(navigate.mock.lastCall![1]!.queryParams).toMatchObject({ status: null, closed_from: null, closed_to: null });
  });

  it('marks the Closed chip for the link\'s lower-case status', () => {
    const { fixture } = withWindow({ status: 'closed', closed_from: from, closed_to: to });
    expect(chip(fixture, 'Closed').getAttribute('aria-pressed')).toBe('true');
    expect(chip(fixture, 'All').getAttribute('aria-pressed')).toBe('false');
  });

  it('still shows an unknown status as no chip', () => {
    const { fixture } = withWindow({ status: 'expired' });
    expect(chip(fixture, 'All').getAttribute('aria-pressed')).toBe('false');
  });
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/trades/trades.routes.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/stores/trades.store.spec.ts`
Expected: FAIL — `queryFor` ignores the window; no `.close-window`; the window counts as two filters.

- [ ] **Step 4: Implement**

`trades.routes.ts`: import `closedWindowQuery, readClosedWindow` from `'./closed-window'`; `queryFor`'s object gains, after `ticker`:

```ts
  // v257: a day link from the daily-R heatmap. A window that cannot be read
  // is sent refused, never dropped (closed-window.ts).
  ...closedWindowQuery(readClosedWindow(
    route.queryParamMap.getAll('closed_from'), route.queryParamMap.getAll('closed_to'))),
```

`trades.store.ts`, `activeFilterCount`:

```ts
      const { page, per_page, sort, openedFrom, openedTo, closedFrom, closedTo, ...filters } = query();
      const ranges = [[openedFrom, openedTo], [closedFrom, closedTo]]
        .filter((bounds) => bounds.some((bound) => bound != null)).length;
      return (
        Object.values(filters).filter(
          (value) => value !== undefined && value !== null && value !== '',
        ).length + ranges
      );
```

and its comment's second paragraph starts "`openedFrom`/`openedTo` and `closedFrom`/`closedTo` are pulled out and each pair counted as at most ONE filter".

`trades.ts`:

1. Import `CLOSED_WINDOW_INVALID, RawParam, closedWindowLabel, closedWindowQuery, readClosedWindow` from `'./closed-window'`.
2. Below the `opened_to` input:

```ts
  // v257: the daily-R heatmap's day link. A repeated parameter arrives as a list.
  readonly closed_from = input<RawParam>();
  readonly closed_to = input<RawParam>();
  private readonly closedWindow = computed(() => readClosedWindow(this.closed_from(), this.closed_to()));
  /** The notice above the table; null without a window. */
  protected readonly closedNote = computed(() =>
    this.closedWindow().kind === 'invalid' ? 'This link holds no readable close window.' : closedWindowLabel(this.closedWindow()));
  /** A refused window replaces whatever rows an earlier query left on screen. */
  protected readonly tableError = computed(() =>
    this.closedWindow().kind === 'invalid' ? CLOSED_WINDOW_INVALID : this.async().error);
```

3. The constructor effect's query gains, after `openedTo`, `...closedWindowQuery(this.closedWindow()),`.
4. In the template, after `<sb-filter-bar …/>` inside `.scope`:

```html
      @if (closedNote(); as note) {
        <p class="close-window" role="note">
          <span>{{ note }}</span>
          <button sb-button variant="ghost" type="button" (click)="navigate({ closed_from: null, closed_to: null })">Remove</button>
        </p>
      }
```

   and on the table's `sb-async`, `[error]="async().error"` becomes `[error]="tableError()"`.
5. `clearFilters` gains `closed_from: null, closed_to: null,` after `opened_to: null,`.
6. `laneSelected` becomes

```ts
  protected readonly laneSelected = computed(() => {
    const value = this.outcome() ?? this.status() ?? this.direction() ?? null;
    // The server compares these without case; so does the chip that is lit.
    return this.laneChips.find((c) => c.value.toLowerCase() === value?.toLowerCase())?.value ?? value;
  });
```

`trades.component.scss`, below the `.scope, .table-body` rule:

```scss
/* v257: the close window of a day link, with its own way out. */
.close-window { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-8); margin: 0; color: var(--text-secondary); font-size: var(--text-table); }
```

- [ ] **Step 5: Run the task's specs**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/trades/closed-window.spec.ts --include src/app/workspaces/trades/trades.routes.spec.ts --include src/app/workspaces/trades/trades.spec.ts --include src/app/stores/trades.store.spec.ts --include src/app/api/api-client.spec.ts --include src/app/workspaces/dashboard/positions-table.spec.ts --include src/app/ui/async-coverage.spec.ts --include src/app/ui/spacing.spec.ts --include src/app/app.routes.spec.ts`
Expected: PASS, 0 failed. (The Dashboard's table sets its window through the store, not the URL, and is unchanged; only its filter count drops from two to one.)

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/trades/closed-window.ts frontend/src/app/workspaces/trades/closed-window.spec.ts \
  frontend/src/app/workspaces/trades/trades.routes.ts frontend/src/app/workspaces/trades/trades.routes.spec.ts
git commit -m "feat(ui): the trades route reads closed_from/closed_to, both or neither (V257-4c)"
git add frontend/src/app/workspaces/trades/trades.ts frontend/src/app/workspaces/trades/trades.component.scss \
  frontend/src/app/workspaces/trades/trades.spec.ts frontend/src/app/stores/trades.store.ts frontend/src/app/stores/trades.store.spec.ts
git commit -m "feat(ui): the trades list names its close window and never widens a bad one (V257-4c)"
```
