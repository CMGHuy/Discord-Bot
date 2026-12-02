# v259 Plan A — Part 6b: frontend, "Held back today"

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-30-v259-intraday-market-trend-gate-design.md](../specs/2026-11-30-v259-intraday-market-trend-gate-design.md) (Section 3 — What the partner sees)
**Index:** [2026-11-30-v259-intraday-trend-shadow_0-index.md](2026-11-30-v259-intraday-trend-shadow_0-index.md) — Global Constraints, Contracts, Parallelisation and the task ledger live there.
**Part 6:** [2026-11-30-v259-intraday-trend-shadow_6-frontend.md](2026-11-30-v259-intraday-trend-shadow_6-frontend.md) — its header carries the payload facts these tasks rely on (holds grouped per setup, `released` = came free, not sent; times UTC ISO, shown as ET via `etClock`).

Part 6 reached the 1500-line cap after V259-21b, so the held-back list continues here. V259-22 builds the panel; V259-22b mounts it on the dashboard and is the plan's last task. Frontend checks: `npm test -- --include <spec>` from `frontend/`; visual checks with Playwright only (never claude-in-chrome), signed in through `node scripts/browse.mjs login`, which loads `.env`'s `ADMIN_USERNAME`/`ADMIN_PASSWORD` in-process and never prints them. No task runs the full suite; CI does.

# Phase 6: frontend (continued)

### Task V259-22: "Held back today" panel with pager

**Model:** sonnet — one paged list panel on the existing `createClientPage`/`tablePerPage` pattern, pure inputs

V259-22 passed the 20 KB cap and is split: this task builds the `sb-held-back` panel and its help copy; **V259-22b** (next) mounts it on the dashboard, checks it at three widths and runs every part-6 spec once.

**Files:**
- Create: `frontend/src/app/workspaces/dashboard/panels/held-back.ts`
- Create: `frontend/src/app/workspaces/dashboard/panels/held-back.component.scss`
- Create: `frontend/src/app/workspaces/dashboard/panels/held-back.spec.ts`
- Modify: `frontend/src/app/workspaces/dashboard/panels/panel-help.ts` and `panel-help.spec.ts`

**Interfaces:**
- Consumes: `IntradayHold`, `etClock(iso)`, `intradayHold`, `utc` (V259-19); `PANEL_HELP.intradayFlips` and the key list in `panel-help.spec.ts` as V259-21 left them. Existing: `createClientPage(rows, perPage)` (`ui/data-table/client-page.ts`), `tablePerPage(id)` (`ui/table-per-page.ts`; reads `PreferencesStore` and `ViewportService`), `PaginationComponent` / `sb-pagination` (`ui/pagination.ts`; inputs `pagination`, `showPerPage`, `announce`; outputs `pageChange`, `perPageChange`), `Panel`, `componentCss`. Pattern: `workspaces/analytics/tabs/override-fidelity-panel.ts` (table + phone cards + pager over 5 rows).
- Produces (index ledger): `sb-held-back` (`HeldBack`, inputs `holds: readonly IntradayHold[]`, `shadow: boolean`); exported `heldRow(hold)`, `heldThen(hold)`; `PANEL_HELP.heldBack`.

Design (spec § 3; `docs/claude/ui-design.md` § Tables and pagers): one row per held setup in first-hold order: ticker (with strategy · horizon under it), side (Long/Short), sector ("—" when the SHORT lane had none), held at in New York time ("11:20–14:35" when held on several passes, else "11:20"), and what became of it. A `released` row means the setup **came free**, not that an alert went out, so the last column reads "re-qualified 14:50 at 143.20 (first qualified 142.10)", "not issued" (held, never free again), or "not held (shadow)". The heading is "Would have held back today" when the gate is in shadow, else "Held back today". Empty: "Nothing would have been held back today." / "Nothing held back today." Tablet and desktop show a table (horizontal scroll inside its wrapper if narrow); a phone shows stacked cards. Client-paged with `tablePerPage('intraday-held-back')` (10 on desktop, 5 on tablet and phone, saved per device class); no pager at 5 rows or fewer. Shown, like Today's flips, only while the gate is shadow or on (or as sb-async's error with Retry).

How it is checked at three widths here: the component spec pins the table-to-cards swap below 640px, the scroll wrapper and the 5-row pager rule; V259-22b checks the mounted list with Playwright at 390, 768 and 1440.

- [ ] **Step 1: Write the failing panel spec** `frontend/src/app/workspaces/dashboard/panels/held-back.spec.ts`:

```ts
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { IntradayHold } from '../../../api/models';
import { PreferencesStore } from '../../../stores/preferences.store';
import { intradayHold, utc } from '../../../stores/intraday-trend.fixture';
import { componentCss } from '../../../ui/testing/component-css';
import { HeldBack, heldRow, heldThen } from './held-back';

const flat = (el: Element | null) => (el?.textContent ?? '').replace(/\s+/g, ' ').trim();
const many = (n: number) => Array.from({ length: n }, (_, i) => intradayHold({ ticker: `T${i}` }));

describe('heldThen', () => {
  it('says "not issued" for a mode-on hold that never came free', () => {
    expect(heldThen(intradayHold())).toBe('not issued');
  });

  it('says "not held (shadow)" for a would-hold', () => {
    expect(heldThen(intradayHold({ mode: 'shadow' }))).toBe('not held (shadow)');
  });

  it('says re-qualified, with both entries, once the setup came free', () => {
    expect(heldThen(intradayHold({ released_at: utc(19, 50), released_entry: 143.2 })))
      .toBe('re-qualified 14:50 at 143.20 (first qualified 142.10)');
    expect(heldThen(intradayHold({ released_at: utc(19, 50), released_entry: null })))
      .toBe('re-qualified 14:50 (first qualified 142.10)');
  });
});

describe('heldRow', () => {
  it('reads the side, the setup, the sector and the held range in New York time', () => {
    expect(heldRow(intradayHold())).toEqual({
      key: 'NVDA|bullish|confluence|swing', ticker: 'NVDA', setup: 'confluence · swing', side: 'Long',
      sector: 'Technology', heldAt: '11:20–14:35', then: 'not issued',
    });
  });

  it('shows one time when held on one pass, Short for bearish and a dash for a missing sector', () => {
    const row = heldRow(intradayHold({ direction: 'bearish', sector: null, last_held_at: utc(16, 20) }));
    expect([row.side, row.sector, row.heldAt]).toEqual(['Short', '—', '11:20']);
  });
});

describe('sb-held-back', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(),
                  { provide: PreferencesStore, useValue: { values: () => ({}), update: () => undefined } }],
    });
  });

  function render(holds: IntradayHold[], shadow = false): HTMLElement {
    const fixture = TestBed.createComponent(HeldBack);
    fixture.componentRef.setInput('holds', holds);
    fixture.componentRef.setInput('shadow', shadow);
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('lists each held setup in first-hold order as a table row and a phone card', () => {
    const el = render([intradayHold({ ticker: 'NVDA' }), intradayHold({ ticker: 'AAPL', direction: 'bearish' })]);
    expect(el.textContent).toContain('Held back today');
    expect([...el.querySelectorAll('table.held thead th')].map(flat)).toEqual(['Ticker', 'Side', 'Sector', 'Held (ET)', 'Then']);
    const rows = [...el.querySelectorAll('table.held tbody tr')];
    expect(rows.map((tr) => flat(tr.querySelector('.ticker')))).toEqual(['NVDA', 'AAPL']);
    expect([...rows[1].querySelectorAll('td')].slice(1).map(flat)).toEqual(['Short', 'Technology', '11:20–14:35', 'not issued']);
    expect(el.querySelectorAll('ul.cards > li.card').length).toBe(2);
    expect(flat(el.querySelector('li.card .lead'))).toBe('NVDA Long 11:20–14:35 ET');
  });

  it('says "would have held back" in shadow', () => {
    const el = render([intradayHold({ mode: 'shadow' })], true);
    expect(el.textContent).toContain('Would have held back today');
    expect(flat(el.querySelector('table.held tbody td:last-child'))).toBe('not held (shadow)');
  });

  it.each([
    [false, 'Nothing held back today.'],
    [true, 'Nothing would have been held back today.'],
  ])('states the empty list (shadow %s)', (shadow, text) => {
    const el = render([], shadow);
    expect(flat(el.querySelector('.empty'))).toBe(text);
    expect(el.querySelector('table.held')).toBeNull();
  });

  it('shows no pager at 5 rows and the pager with its size menu from 6', () => {
    expect(render(many(5)).querySelector('sb-pagination')).toBeNull();
    expect(render(many(6)).querySelector('sb-pagination')).not.toBeNull();
  });

  it('swaps the table for cards below 640px and lets the table scroll inside its wrapper', () => {
    const css = componentCss('app/workspaces/dashboard/panels/held-back.ts');
    expect(css).toMatch(/\.cards \{[^}]*display: none;/);
    expect(css).toMatch(/\.table-wrap \{[^}]*overflow-x: auto;/);
    expect(css).toMatch(/@media \(max-width: 639px\) \{[^@]*\.table-wrap \{\s*display: none;\s*\}/);
    expect(css).toMatch(/@media \(max-width: 639px\) \{[^@]*\.cards \{\s*display: grid;\s*\}/);
  });
});
```

- [ ] **Step 2: Write the failing help-copy test**

In `frontend/src/app/workspaces/dashboard/panels/panel-help.spec.ts`: the expected key list becomes `['exposureByHorizon', 'heldBack', 'intradayFlips', 'marketMovers', 'openPositions', 'recentActivity', 'tradingPerformance', 'watchlist']`; append to the A4 describe:

```ts
  it('says re-qualified means came free, not sent (v259)', () => {
    expect(PANEL_HELP.heldBack).toContain('came free on a later scan');
    expect(PANEL_HELP.heldBack).toContain('only if every other check still passes');
  });
```

- [ ] **Step 3: Run both specs to verify they fail**

Run (from `frontend/`): `npm test -- --include src/app/workspaces/dashboard/panels/held-back.spec.ts --include src/app/workspaces/dashboard/panels/panel-help.spec.ts`
Expected: FAIL — `./held-back` cannot be resolved; `heldBack` missing from `PANEL_HELP`.

- [ ] **Step 4: Add the help copy** — in `panel-help.ts`, inside `PANEL_HELP` before `intradayFlips`:

```ts
  heldBack:
    'Setups the intraday trend gate held back today: a new long while SPY trended down, a new short while '
    + 'it trended up. In shadow nothing is held and the list shows what would have been. "Re-qualified" means '
    + 'the setup came free on a later scan; it is sent only if every other check still passes. Times are New York.',
```

- [ ] **Step 5: Write the panel** `frontend/src/app/workspaces/dashboard/panels/held-back.ts`:

```ts
import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { IntradayHold } from '../../../api/models';
import { etClock } from '../../../stores/intraday-trend.store';
import { createClientPage } from '../../../ui/data-table/client-page';
import { Panel } from '../../../ui/layout';
import { PaginationComponent } from '../../../ui/pagination';
import { tablePerPage } from '../../../ui/table-per-page';
import { PANEL_HELP } from './panel-help';

export interface HeldRow {
  key: string;
  ticker: string;
  setup: string;
  side: 'Long' | 'Short';
  sector: string;
  heldAt: string;
  then: string;
}

const SIDE: Record<IntradayHold['direction'], HeldRow['side']> = { bullish: 'Long', bearish: 'Short' };
const price = (n: number) => n.toFixed(2);

/** What became of a held setup. A `released` row means it came free on a later
 *  pass, not that an alert went out, so it reads "re-qualified", never "issued". */
export function heldThen(hold: IntradayHold): string {
  if (hold.released_at) {
    const at = etClock(hold.released_at) ?? '—';
    const entry = hold.released_entry === null ? '' : ` at ${price(hold.released_entry)}`;
    return `re-qualified ${at}${entry} (first qualified ${price(hold.first_entry)})`;
  }
  return hold.mode === 'shadow' ? 'not held (shadow)' : 'not issued';
}

export function heldRow(hold: IntradayHold): HeldRow {
  const first = etClock(hold.first_held_at) ?? '—';
  const last = etClock(hold.last_held_at);
  return {
    key: `${hold.ticker}|${hold.direction}|${hold.strategy}|${hold.horizon}`,
    ticker: hold.ticker, setup: `${hold.strategy} · ${hold.horizon}`, side: SIDE[hold.direction],
    sector: hold.sector ?? '—', heldAt: last && last !== first ? `${first}–${last}` : first, then: heldThen(hold),
  };
}

/** v259: today's held (or, in shadow, would-hold) setups, first-hold order (spec § 3). */
@Component({
  selector: 'sb-held-back',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Panel, PaginationComponent],
  template: `
    <sb-panel [heading]="heading()" [description]="about">
      @if (rows().length) {
        <div class="table-wrap"><table class="held">
          <thead><tr><th scope="col">Ticker</th><th scope="col">Side</th><th scope="col">Sector</th>
            <th scope="col">Held (ET)</th><th scope="col">Then</th></tr></thead>
          <tbody>@for (row of page.visible(); track row.key) {
            <tr>
              <td><span class="ticker">{{ row.ticker }}</span><span class="setup">{{ row.setup }}</span></td>
              <td>{{ row.side }}</td><td>{{ row.sector }}</td><td class="num">{{ row.heldAt }}</td><td>{{ row.then }}</td>
            </tr>
          }</tbody>
        </table></div>
        <ul class="cards">@for (row of page.visible(); track row.key) {
          <li class="card">
            <div class="lead"><span class="ticker">{{ row.ticker }}</span><span>{{ row.side }}</span><span class="num">{{ row.heldAt }} ET</span></div>
            <div class="sub">{{ row.sector }} · {{ row.setup }}</div>
            <div class="sub">{{ row.then }}</div>
          </li>
        }</ul>
        @if (rows().length > 5) {
          <sb-pagination [pagination]="page.pageSpec()" [showPerPage]="true" [announce]="true"
                         (pageChange)="page.setPage($event)" (perPageChange)="perPage.set($event)" />
        }
      } @else {
        <p class="empty">{{ emptyText() }}</p>
      }
    </sb-panel>
  `,
  styleUrl: './held-back.component.scss',
})
export class HeldBack {
  protected readonly about = PANEL_HELP.heldBack;
  readonly holds = input<readonly IntradayHold[]>([]);
  readonly shadow = input(false);

  protected readonly rows = computed(() => this.holds().map(heldRow));
  protected readonly perPage = tablePerPage('intraday-held-back');
  protected readonly page = createClientPage<HeldRow>(() => this.rows(), () => this.perPage.value());
  protected readonly heading = computed(() => (this.shadow() ? 'Would have held back today' : 'Held back today'));
  protected readonly emptyText = computed(() =>
    (this.shadow() ? 'Nothing would have been held back today.' : 'Nothing held back today.'));
}
```

`frontend/src/app/workspaces/dashboard/panels/held-back.component.scss`:

```scss
@use 'sb' as *;

:host {
  display: block;
}
.table-wrap {
  margin-top: var(--space-8);
  overflow-x: auto;
}
.held {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--text-table);
}
.held th {
  padding: var(--space-4) var(--space-8);
  border-bottom: 1px solid var(--border);
  color: var(--text-secondary);
  font-weight: 600;
  text-align: left;
  white-space: nowrap;
}
.held td {
  padding: var(--space-6) var(--space-8);
  border-bottom: 1px solid var(--border);
  vertical-align: top;
}
.num {
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.ticker {
  font-family: var(--font-mono);
  color: var(--text);
}
.setup {
  display: block;
  color: var(--text-muted);
  font-size: var(--text-chip);
}
.cards {
  display: none;
  gap: var(--space-6);
  margin: var(--space-8) 0 0;
  padding: 0;
  list-style: none;
}
.card {
  padding: var(--space-8) 0;
  border-bottom: 1px solid var(--border);
}
.card .lead {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: var(--space-6) var(--space-10);
}
.card .sub {
  color: var(--text-secondary);
  font-size: var(--text-chip);
}
.empty {
  margin: var(--space-8) 0 0;
  color: var(--text-muted);
  font-size: var(--text-chip);
}
@include phone {
  .table-wrap {
    display: none;
  }
  .cards {
    display: grid;
  }
}
```

- [ ] **Step 6: Run both specs to verify they pass**

Run (from `frontend/`): `npm test -- --include src/app/workspaces/dashboard/panels/held-back.spec.ts --include src/app/workspaces/dashboard/panels/panel-help.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/workspaces/dashboard/panels/held-back.ts \
  frontend/src/app/workspaces/dashboard/panels/held-back.component.scss \
  frontend/src/app/workspaces/dashboard/panels/held-back.spec.ts \
  frontend/src/app/workspaces/dashboard/panels/panel-help.ts frontend/src/app/workspaces/dashboard/panels/panel-help.spec.ts
git commit -m "feat(v259): Held back today panel with pager and its help copy"
```

### Task V259-22b: Mount "Held back today" on the dashboard and close the part

**Model:** sonnet — one slot on the dashboard plus its spec updates, checked at three widths; the plan's last task

Second half of the split V259-22: the panel exists (V259-22); this task mounts it after Today's flips, only while the gate is shadow or on, checks the dashboard at three widths and runs every part-6 spec together once. No full-suite run: CI runs it after the push, and `/close-out` resolves `Bump:` (bot minor · ui minor).

**Files:**
- Modify: `frontend/src/app/workspaces/dashboard/dashboard.ts` (imports, `imports:` array, `PAGE_ORDER`, class doc, template after the `flips-async` block from V259-21b)
- Modify: `frontend/src/app/workspaces/dashboard/dashboard.spec.ts` (panel-order test, secondary-slot test, a new describe)

**Interfaces:**
- Consumes: `HeldBack` / `sb-held-back` (V259-22); on `Dashboard`, `intraday`, `intradayShown`, `intradayError`, and in `dashboard.spec.ts` the double `intradayStub` that `seed()` provides (V259-21b); `intradayResponse` (V259-19). Existing in `dashboard.spec.ts`: `seed()`, `flushTradeGroups()`, `payload()`.
- Produces: the `.held-async` secondary slot; final `PAGE_ORDER` `['performance', 'positions', 'activity', 'flips', 'held', 'movers']`.

- [ ] **Step 1: Write the failing dashboard tests**

In `frontend/src/app/workspaces/dashboard/dashboard.spec.ts`: the panel-order test expects `['performance', 'positions', 'activity', 'flips', 'held', 'movers']`; the secondary-slot test uses `const names = ['activity-async', 'flips-async', 'held-async', 'movers-async'];`; append:

```ts
describe('Dashboard held-back list (v259)', () => {
  async function render(setup: () => void = () => undefined): Promise<HTMLElement> {
    const { fixture, backend } = seed();
    setup();
    fixture.detectChanges();
    flushTradeGroups(backend);
    backend.expectOne('/api/v1/dashboard?mode=today').flush(payload());
    await fixture.whenStable();
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('shows the would-have list in shadow, after Today\'s flips', async () => {
    const el = await render();
    const held = el.querySelector('.held-async sb-held-back')!;
    expect(held.textContent).toContain('Would have held back today');
    expect(held.querySelectorAll('table.held tbody tr').length).toBe(1);
  });

  it('says "Held back today" when the gate is on', async () => {
    const el = await render(() => intradayStub.response.set(intradayResponse({ mode: 'on' })));
    expect(el.querySelector('.held-async')?.textContent).toContain('Held back today');
    expect(el.querySelector('.held-async')?.textContent).not.toContain('Would have');
  });

  it('leaves the list out when the gate is off', async () => {
    const el = await render(() => intradayStub.response.set(
      { mode: 'off', session: null, state: null, flips: [], holds: [] }));
    expect(el.querySelector('.held-async')).toBeNull();
  });
});
```

- [ ] **Step 2: Run the dashboard spec to verify it fails**

Run (from `frontend/`): `npm test -- --include src/app/workspaces/dashboard/dashboard.spec.ts`
Expected: FAIL — no `.held-async`; the panel order and secondary-slot lists differ.

- [ ] **Step 3: Wire the list into the dashboard** — `frontend/src/app/workspaces/dashboard/dashboard.ts`: add `import { HeldBack } from './panels/held-back';` beside `IntradayFlips`, add `HeldBack` to the `imports:` array after `IntradayFlips`, change `PAGE_ORDER` to `['performance', 'positions', 'activity', 'flips', 'held', 'movers']`, in the class doc change "Today's flips (v259, ...)" to "Today's flips and Held back today (v259, only while the intraday gate is shadow or on)", and right after the `@if (intradayShown()) { ... flips-async ... }` block:

```html
    @if (intradayShown()) {
      <sb-async page-secondary class="held-async" [error]="intradayError()" [empty]="false"
                emptyReason="measured-zero" emptyTitle="Held back today"
                [skeletonRows]="3" [skeletonCols]="4"
                (retry)="intraday.refresh()">
        <sb-held-back [holds]="intraday.holds()" [shadow]="intraday.shadow()" />
      </sb-async>
    }
```

- [ ] **Step 4: Run the dashboard spec to verify it passes**

Run (from `frontend/`): `npm test -- --include src/app/workspaces/dashboard/dashboard.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 5: Check phone, tablet and desktop** (Playwright only; local admin from this worktree on `http://localhost:1234`):

1. From `frontend/`: `node scripts/browse.mjs login --base http://localhost:1234` (loads `.env`'s `ADMIN_USERNAME`/`ADMIN_PASSWORD` in-process; never print them), then `node scripts/layout-audit.mjs --base http://localhost:1234` — must exit 0 at 390, 768 and 1440.
2. Write `<your scratchpad>/intraday-shots.mjs` (not committed; it mocks the endpoint with a shadow day of 12 holds, so the pager shows):

```js
// From frontend/: node <scratchpad>/intraday-shots.mjs <outDir> "<css selector>" [widths] [click selector]
import { mkdirSync } from 'node:fs';
import { createRequire } from 'node:module';
import { homedir } from 'node:os';
import { join } from 'node:path';

const require = createRequire(join(process.cwd(), 'package.json'));
const { chromium } = require('playwright');
const [out, selector, widths = '390,768,1440', click] = process.argv.slice(2);
const BASE = 'http://localhost:1234';
const PROFILE = join(process.env.LOCALAPPDATA ?? join(homedir(), '.cache'), 'swingbot-playwright', 'profile');
const utc = (h, m) => new Date(Date.UTC(2026, 11, 1, h, m)).toISOString();
const flip = (h, m, from, to) => ({ flipped_at: utc(h, m), from_state: from, to_state: to, spy_close: 651.2,
  vwap: 652.05, ema_fast: 651.5, ema_slow: 651.9 });
const TICKERS = ['NVDA', 'AAPL', 'MSFT', 'AMD', 'META', 'TSLA', 'AMZN', 'GOOGL', 'NFLX', 'ORCL', 'CRM', 'AVGO'];
const hold = (ticker, i) => ({ ticker, direction: i % 3 ? 'bullish' : 'bearish', strategy: 'confluence',
  horizon: 'swing', sector: i % 3 ? 'Technology' : null, mode: i % 4 ? 'on' : 'shadow',
  reason: i % 3 ? 'intraday_trend_down' : 'intraday_trend_up', first_held_at: utc(16, 20 + i),
  last_held_at: utc(19, 35), first_entry: 142.1 + i, first_stop: 139.5 + i,
  released_at: i % 2 ? utc(19, 50) : null, released_entry: i % 2 ? 143.2 + i : null });
const BODY = { mode: 'shadow', session: { date: '2026-12-01', open: utc(14, 30), close: utc(21, 0), early_close: false },
  state: { state: 'UP', since: utc(19, 30) },
  flips: [flip(15, 30, 'NEUTRAL', 'UP'), flip(16, 15, 'UP', 'DOWN'), flip(19, 30, 'DOWN', 'UP')],
  holds: TICKERS.map(hold) };

mkdirSync(out, { recursive: true });
const context = await chromium.launchPersistentContext(PROFILE, { headless: true });
await context.route('**/api/v1/market/intraday', (route) => route.fulfill({ json: BODY }));
const page = context.pages()[0] ?? (await context.newPage());
for (const width of widths.split(',').map(Number)) {
  await page.setViewportSize({ width, height: 900 });
  await page.goto(`${BASE}/dashboard`, { waitUntil: 'load' });
  await page.waitForTimeout(1500);
  if (click) { await page.locator(click).first().click(); await page.waitForTimeout(400); }
  const target = page.locator(selector).first();
  if (!(await target.isVisible())) { console.log(`${width}: ${selector} not visible`); continue; }
  await target.screenshot({ path: join(out, `${width}.png`) });
  const scrollX = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  console.log(`${width}: ${join(out, `${width}.png`)} page-scroll-x ${scrollX}`);
}
await context.close();
```

3. Run `node <scratchpad>/intraday-shots.mjs <scratchpad>/held "sb-held-back"`; all three lines must print `page-scroll-x 0`. Read the three PNGs (3 image reads, cap 4): 1440 shows 10 table rows and the pager; 768 shows 5 table rows (any horizontal scroll stays inside `.table-wrap`) and the pager; 390 shows 5 stacked cards and a pager whose controls are 44 px targets. The heading reads "Would have held back today". Fix before the commit if not.

- [ ] **Step 6: Run every part-6 spec together once** (the plan's last task; narrow, not the full suite — CI runs that after the push, and `/close-out` resolves `Bump:`)

Run (from `frontend/`): `npm test -- --include src/app/stores/intraday-trend.store.spec.ts --include src/app/api/api-client.spec.ts --include src/app/shell/regime-banner.spec.ts --include src/app/shell/intraday-pill.spec.ts --include src/app/shell/shell.spec.ts --include src/app/workspaces/dashboard/panels/intraday-flips.spec.ts --include src/app/workspaces/dashboard/panels/held-back.spec.ts --include src/app/workspaces/dashboard/panels/panel-help.spec.ts --include src/app/workspaces/dashboard/dashboard.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/workspaces/dashboard/dashboard.ts frontend/src/app/workspaces/dashboard/dashboard.spec.ts
git commit -m "feat(v259): Held back today on the dashboard while the intraday gate is shadow or on"
```

