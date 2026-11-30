# v257 — Analytics overview charts, part 2c: daily-R heatmap

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v255-chart-visualizations-design.md](../specs/2026-11-26-v255-chart-visualizations-design.md) (§2.3, §2.4)
**Index:** [2026-11-29-v257-analytics-overview-charts_0-index.md](2026-11-29-v257-analytics-overview-charts_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff (3, 4, 6, 7, 9) apply to every task here.

Tasks, in file order: V257-3, V257-3b, V257-3c, V257-3d, after V257-2b. Part 2's header states the rules shared by every panel: error, then loading, then empty, then the chart; the ledger is named from the payload. V257-1b's `emptyScopeText`, `Async` import, `.thin` and `.weak-note` are in `overview.ts` and its stylesheet.

### Task V257-3: Daily-R grid, colour cap, labels and header

**Model:** sonnet — a pure module with every rule fixed below.

Split from the ledger row at 20 KB: V257-3b builds the component, V257-3c gives it keys and a readout, V257-3d puts it on the overview.

**Files:**
- Create: `frontend/src/app/ui/daily-r-grid.ts`
- Create: `frontend/src/app/ui/daily-r-grid.spec.ts`

**Interfaces:**
- Consumes: V255-4 `DailyRDay`, `AnalyticsDailyR`, `signedR`, `nCaption`, `isSmallN`, `ledgerLabel`, `R_BASIS_LABEL`, `WEAK_LEDGER_NOTE`.
- Produces: `interface WeekRow {monday: string; days: (DailyRDay | null)[]}`; `weekRows(days: readonly DailyRDay[]): WeekRow[]` (ascending, Mon–Fri, weeks without closes included); `colourCap(days, closingDays: number): {cap: number; p95: boolean}`; `capLegend(c): string`; `cellStep(r: number, cap: number): number` (−4..4); `dayAriaLabel(d: DailyRDay): string`; `weekendCount(days): number`; `weekendNote(count): string | null`; `weekLabel(monday): string`; `dayLabel(date): string`; `tradesText(n): string`; `moveIndex(key: string, index: number, count: number): number | null`; `interface DailyRHeader {caption: string; summary: string; smallN: boolean}`; `dailyRHeader(d: AnalyticsDailyR | null): DailyRHeader | null`; `HEATMAP_CAPTION`.

Rules (spec §2.3, §2.4; Handoff 9):

- Dates are the server's UTC close days and are read as UTC. A weekend day is in no cell, in the hidden table, and counted in the legend.
- Cap: nearest-rank P95 of |R| at `closingDays ≥ 20`, else ±3R. A P95 of 0 (every day flat) falls back to ±3R.

- [ ] **Step 1: Write the failing grid test**

Create `frontend/src/app/ui/daily-r-grid.spec.ts`:

```ts
import { describe, expect, it } from 'vitest';

import { AnalyticsDailyR, DailyRDay } from '../api/models';
import {
  HEATMAP_CAPTION, capLegend, cellStep, colourCap, dailyRHeader, dayAriaLabel, dayLabel, moveIndex, weekLabel, weekRows,
  weekendCount, weekendNote,
} from './daily-r-grid';

const day = (date: string, r = 1, n = 1): DailyRDay => ({ date, r, n, trades: [] });

describe('weekRows (v255 §2.3)', () => {
  it('puts each close day under its weekday, Monday to Friday', () => {
    const [mon, fri] = [day('2026-11-16'), day('2026-11-20')];
    expect(weekRows([mon, fri])).toEqual([{ monday: '2026-11-16', days: [mon, null, null, null, fri] }]);
  });

  it('is ascending, keeps the weeks without closes, and crosses a year', () => {
    const rows = weekRows([day('2026-12-21'), day('2027-01-08')]);
    expect(rows.map((w) => w.monday)).toEqual(['2026-12-21', '2026-12-28', '2027-01-04']);
    expect(rows[1].days).toEqual([null, null, null, null, null]);
  });

  it('does not depend on the order it is given, nor on a daylight-saving change', () => {
    const rows = weekRows([day('2026-03-30'), day('2026-03-27')]);
    expect(rows.map((w) => w.monday)).toEqual(['2026-03-23', '2026-03-30']);
  });

  it('leaves weekend closes out, and has no week for weekend-only closes', () => {
    expect(weekRows([day('2026-11-20'), day('2026-11-21')])).toHaveLength(1);
    expect(weekRows([day('2026-11-21'), day('2026-11-22')])).toEqual([]);
    expect(weekRows([])).toEqual([]);
  });
});

describe('weekend closes (Handoff 9)', () => {
  it('counts and words them', () => {
    expect(weekendCount([day('2026-11-20'), day('2026-11-21'), day('2026-11-22')])).toBe(2);
    expect([weekendNote(0), weekendNote(1), weekendNote(2)])
      .toEqual([null, '1 weekend close day not drawn', '2 weekend close days not drawn']);
  });
});

describe('colourCap (v255 §2.3, Review Focus 2)', () => {
  const days = (count: number) => Array.from({ length: count }, (_, i) => day('2026-11-16', i % 2 ? -(i + 1) / 10 : (i + 1) / 10));

  it('uses the 95th percentile of |R| from 20 closing days, a fixed 3R below', () => {
    expect(colourCap(days(20), 20)).toEqual({ cap: 1.9, p95: true });
    expect(colourCap(days(19), 19)).toEqual({ cap: 3, p95: false });
    expect(colourCap([], 0)).toEqual({ cap: 3, p95: false });
  });

  it('keeps one outlier from washing the grid out', () => {
    const list = [...Array.from({ length: 39 }, () => day('2026-11-16', -1)), day('2026-11-17', 40)];
    expect(colourCap(list, 40)).toEqual({ cap: 1, p95: true });
  });

  it('falls back to 3R when every day is flat', () => {
    expect(colourCap(Array.from({ length: 20 }, () => day('2026-11-16', 0)), 20)).toEqual({ cap: 3, p95: false });
  });

  it('states the scale in use', () => {
    expect(capLegend({ cap: 2.38, p95: true })).toBe('colour capped at ±2.4R (95th percentile of days)');
    expect(capLegend({ cap: 3, p95: false })).toBe('colour capped at ±3R (fixed scale)');
  });
});

describe('cellStep', () => {
  it('steps by quarter of the cap, signed, and clamps beyond it', () => {
    expect([0.1, 0.75, 0.76, 2, 3, 9].map((r) => cellStep(r, 3))).toEqual([1, 1, 2, 3, 4, 4]);
    expect([-0.1, -9].map((r) => cellStep(r, 3))).toEqual([-1, -4]);
    expect(Object.is(cellStep(0, 3), 0)).toBe(true);
    expect(Object.is(cellStep(-0, 3), 0)).toBe(true);
  });
});

describe('labels', () => {
  it('names a day for a screen reader (Review Focus 4)', () => {
    expect(dayAriaLabel(day('2026-11-20', 2.4, 3))).toBe('Fri 20 Nov, +2.4R, 3 trades');
    expect(dayAriaLabel(day('2026-11-16', -1, 1))).toBe('Mon 16 Nov, −1.0R, 1 trade');
    expect(dayAriaLabel(day('2026-11-16', 0, 2))).toBe('Mon 16 Nov, 0.0R, 2 trades');
    expect([dayLabel('2027-01-01'), weekLabel('2026-11-16')]).toEqual(['Fri 1 Jan', '16 Nov']);
  });
});

describe('dailyRHeader (v255 §2.3, §2.4)', () => {
  const body = (over: Partial<AnalyticsDailyR> = {}): AnalyticsDailyR => ({
    days: [day('2026-11-18', -1), day('2026-11-20', 2.4, 3)], closing_days: 2, skipped_n: 0, as_of: '2026-11-20',
    scope: { from: null, to: null, ledger: 'main', strategy: null, horizon: null, direction: null }, n: 40, ...over,
  });
  const scope = (ledger: 'weak' | 'both') => ({ ...body().scope, ledger });

  it('states N, ledger, basis and the last close, with a one-line summary', () => {
    expect(dailyRHeader(body())).toEqual({
      caption: 'N=40 · main ledger · realised, before tax; gross of fees · as of 20 Nov',
      summary: 'Daily R, N=40, 2 close days, main ledger', smallN: false,
    });
  });

  it('says too few to judge, flags the weak ledger and names the trades left out', () => {
    const head = dailyRHeader(body({ n: 12, closing_days: 1, skipped_n: 2, scope: scope('both') }))!;
    expect(head.smallN).toBe(true);
    expect(head.caption).toBe('N=12, too few trades to judge · main + weak ledgers · realised, before tax; gross of fees'
      + ' · as of 20 Nov · includes weak-ledger trades (unvalidated) · 2 without a computable R left out');
    expect(head.summary).toBe('Daily R, N=12, 1 close day, main + weak ledgers');
  });

  it('is null for no payload and for an empty scope, and leaves out an unknown as-of', () => {
    expect([dailyRHeader(null), dailyRHeader(body({ days: [], n: 0, as_of: null }))]).toEqual([null, null]);
    expect(dailyRHeader(body({ as_of: null }))!.caption).not.toContain('as of');
  });

  it('frames the grid as review, with no streak language', () => {
    expect(HEATMAP_CAPTION).toBe(
      'Realised R by close day. Open trades are not included; a close day is not the day the trade was taken.');
  });
});

describe('moveIndex', () => {
  it('moves one day per arrow, stops at the ends, and jumps with Home and End', () => {
    expect([moveIndex('ArrowRight', 1, 4), moveIndex('ArrowDown', 1, 4)]).toEqual([2, 2]);
    expect([moveIndex('ArrowLeft', 1, 4), moveIndex('ArrowUp', 1, 4)]).toEqual([0, 0]);
    expect([moveIndex('ArrowRight', 3, 4), moveIndex('ArrowLeft', 0, 4)]).toEqual([3, 0]);
    expect([moveIndex('Home', 2, 4), moveIndex('End', 2, 4)]).toEqual([0, 3]);
    expect([moveIndex('Enter', 1, 4), moveIndex('Tab', 1, 4), moveIndex('End', 0, 0)]).toEqual([null, null, null]);
  });
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/daily-r-grid.spec.ts`
Expected: FAIL — `./daily-r-grid` does not exist.

- [ ] **Step 2: Implement the grid module**

Create `frontend/src/app/ui/daily-r-grid.ts`:

```ts
import { AnalyticsDailyR, DailyRDay } from '../api/models';
import { R_BASIS_LABEL, WEAK_LEDGER_NOTE, isSmallN, ledgerLabel, nCaption, signedR } from './chart/aggregate-caption';

/**
 * v255 §2.3 -- the daily-R heatmap's arithmetic. Days are the server's UTC
 * close dates (`pnl_calendar.day_of`), so every date here is read as UTC: a
 * reader's time zone or a daylight-saving change never moves a close.
 */
export interface WeekRow {
  monday: string;
  days: (DailyRDay | null)[];
}

export interface ColourCap {
  cap: number;
  p95: boolean;
}

const DAY_MS = 86_400_000;
const MIN_DAYS_FOR_P95 = 20;
const FIXED_CAP = 3;
const STEPS = 4;
const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

const utc = (date: string): Date => new Date(`${date}T00:00:00Z`);
const iso = (ms: number): string => new Date(ms).toISOString().slice(0, 10);
/** Monday 0 … Sunday 6. */
const weekday = (date: string): number => (utc(date).getUTCDay() + 6) % 7;
const isWeekend = (d: DailyRDay): boolean => weekday(d.date) > 4;
const mondayOf = (date: string): number => utc(date).getTime() - weekday(date) * DAY_MS;

/** Mon-Fri weeks from the first close to the last, the empty ones included. */
export function weekRows(days: readonly DailyRDay[]): WeekRow[] {
  const byDate = new Map(days.filter((d) => !isWeekend(d)).map((d) => [d.date, d]));
  const dates = [...byDate.keys()].sort();
  if (!dates.length) return [];
  const last = mondayOf(dates[dates.length - 1]);
  const rows: WeekRow[] = [];
  for (let monday = mondayOf(dates[0]); monday <= last; monday += 7 * DAY_MS) {
    rows.push({
      monday: iso(monday),
      days: [0, 1, 2, 3, 4].map((i) => byDate.get(iso(monday + i * DAY_MS)) ?? null),
    });
  }
  return rows;
}

export function weekendCount(days: readonly DailyRDay[]): number {
  return days.filter(isWeekend).length;
}

export function weekendNote(count: number): string | null {
  return count > 0 ? `${count} weekend close day${count === 1 ? '' : 's'} not drawn` : null;
}

/** Nearest-rank P95 of |R| once there are enough days to have one. */
export function colourCap(days: readonly DailyRDay[], closingDays: number): ColourCap {
  const sizes = days.map((d) => Math.abs(d.r)).sort((a, b) => a - b);
  const cap = sizes[Math.ceil(sizes.length * 0.95) - 1] ?? 0;
  return closingDays >= MIN_DAYS_FOR_P95 && cap > 0 ? { cap, p95: true } : { cap: FIXED_CAP, p95: false };
}

export function capLegend(c: ColourCap): string {
  return c.p95
    ? `colour capped at ±${c.cap.toFixed(1)}R (95th percentile of days)`
    : `colour capped at ±${FIXED_CAP}R (fixed scale)`;
}

/** −4..4: quarters of the cap, the last one open; 0 only for a flat day. */
export function cellStep(r: number, cap: number): number {
  if (r === 0 || !(cap > 0)) return 0;
  const step = Math.min(STEPS, Math.max(1, Math.ceil((Math.abs(r) / cap) * STEPS)));
  return r < 0 ? -step : step;
}

/** `16 Nov`. */
export function weekLabel(monday: string): string {
  const at = utc(monday);
  return `${at.getUTCDate()} ${MONTHS[at.getUTCMonth()]}`;
}

/** `Fri 20 Nov`. */
export function dayLabel(date: string): string {
  return `${WEEKDAYS[utc(date).getUTCDay()]} ${weekLabel(date)}`;
}

export const tradesText = (n: number): string => `${n} ${n === 1 ? 'trade' : 'trades'}`;

export function dayAriaLabel(d: DailyRDay): string {
  return `${dayLabel(d.date)}, ${signedR(d.r, 1)}, ${tradesText(d.n)}`;
}

export const HEATMAP_CAPTION =
  'Realised R by close day. Open trades are not included; a close day is not the day the trade was taken.';

export interface DailyRHeader {
  caption: string;
  summary: string;
  smallN: boolean;
}

/** Null when there is nothing to draw: no payload, or no closes in scope. */
export function dailyRHeader(d: AnalyticsDailyR | null): DailyRHeader | null {
  if (!d || !d.days.length) return null;
  const ledger = d.scope.ledger;
  const daysText = `${d.closing_days} close day${d.closing_days === 1 ? '' : 's'}`;
  return {
    caption: [
      nCaption(d.n), ledgerLabel(ledger), R_BASIS_LABEL,
      ...(d.as_of ? [`as of ${weekLabel(d.as_of)}`] : []),
      ...(ledger === 'main' ? [] : [WEAK_LEDGER_NOTE]),
      ...(d.skipped_n > 0 ? [`${d.skipped_n} without a computable R left out`] : []),
    ].join(' · '),
    summary: `Daily R, N=${d.n.toLocaleString('en-US')}, ${daysText}, ${ledgerLabel(ledger)}`,
    smallN: isSmallN(d.n),
  };
}

/** The day an arrow, Home or End moves to; null for any other key. */
export function moveIndex(key: string, index: number, count: number): number | null {
  if (count === 0) return null;
  const targets: Record<string, number> = {
    ArrowRight: index + 1, ArrowDown: index + 1, ArrowLeft: index - 1, ArrowUp: index - 1, Home: 0, End: count - 1,
  };
  const target = targets[key];
  return target === undefined ? null : Math.min(count - 1, Math.max(0, target));
}
```

Run the Step 1 command. Expected: PASS.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/app/ui/daily-r-grid.ts frontend/src/app/ui/daily-r-grid.spec.ts
git commit -m "feat(ui): daily-R grid, colour cap, labels and header (V257-3)"
```

### Task V257-3b: The daily-R heatmap component

**Model:** sonnet — one presentational component over V257-3's module; both orientations are decided below.

Split at 20 KB: V257-3c adds the one tab stop, the arrow keys and the hover readout.

**Files:**
- Create: `frontend/src/app/ui/daily-r-heatmap.ts`
- Create: `frontend/src/app/ui/daily-r-heatmap.component.scss`
- Create: `frontend/src/app/ui/daily-r-heatmap.spec.ts`

**Interfaces:**
- Consumes: V257-3 (all but `dailyRHeader`, `HEATMAP_CAPTION`, `tradesText`, `moveIndex`); `ViewportService.isPhone`, `viewportStub` (V254-2); `componentCss`, `ruleBody` (V252-5); token `--hit-min` (44px below 1024 or on a coarse pointer, 24px otherwise).
- Produces: `DailyRHeatmap` (`sb-daily-r-heatmap`): inputs `days: readonly DailyRDay[]`, `closingDays: number`, `label: string` (required; the accessible name); output `daySelected: DailyRDay`; each close day is `button.day[data-date]`. Nothing here imports V257-4's panel; V257-4 binds `daySelected`.

Rules (spec §2.3; Review Focus 3, 4):

- Cells are `max(28px, var(--hit-min))`: 28px with a mouse on a desktop, 44px on every touch or narrow screen. On a phone each is at least 44px wide, five across.
- Only a day with closes is a button; a day without is an empty cell in the base surface.
- From 640px weeks are columns and the grid scrolls in its own container, starting at the latest week. On a phone weeks are rows, the latest on top, and nothing scrolls sideways.
- No totals and no streak words in the cells. A `+` or `−` glyph repeats the colour.

- [ ] **Step 1: Write the failing component test**

Create `frontend/src/app/ui/daily-r-heatmap.spec.ts`:

```ts
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { DailyRDay } from '../api/models';
import { Viewport, ViewportService } from './breakpoints';
import { DailyRHeatmap } from './daily-r-heatmap';
import { componentCss, ruleBody } from './testing/component-css';
import { viewportStub } from './testing/viewport-stub';

const day = (date: string, r: number, n = 1): DailyRDay => ({ date, r, n, trades: [] });
/** Two weeks and a weekend close; the latest weekday close is Fri 20 Nov. */
const DAYS = [
  day('2026-11-09', -1.2, 2), day('2026-11-12', 0.5), day('2026-11-18', 0), day('2026-11-20', 2.4, 3), day('2026-11-21', 1),
];

function mount(viewport: Viewport, days: readonly DailyRDay[] = DAYS, closingDays = days.length) {
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({
    providers: [provideZonelessChangeDetection(),
      { provide: ViewportService, useValue: viewportStub(viewport, { finePointer: viewport !== 'xs' }) }],
  });
  const fixture = TestBed.createComponent(DailyRHeatmap);
  fixture.componentRef.setInput('days', days);
  fixture.componentRef.setInput('closingDays', closingDays);
  fixture.componentRef.setInput('label', 'Daily R, N=8, main ledger');
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  const buttons = () => [...el.querySelectorAll<HTMLButtonElement>('button.day')];
  const labels = () => buttons().map((b) => b.getAttribute('aria-label'));
  return { fixture, el, buttons, labels };
}

const ASCENDING = [
  'Mon 9 Nov, −1.2R, 2 trades', 'Thu 12 Nov, +0.5R, 1 trade', 'Wed 18 Nov, 0.0R, 1 trade', 'Fri 20 Nov, +2.4R, 3 trades',
];

describe('sb-daily-r-heatmap (v255 §2.3)', () => {
  afterEach(() => vi.restoreAllMocks());

  it('draws weeks as columns from 640px, oldest first, one button per close day', () => {
    for (const viewport of ['sm', 'md', 'lg'] as const) {
      const { el, labels } = mount(viewport);
      expect(el.querySelector('.weeks')!.classList).not.toContain('phone');
      expect(labels()).toEqual(ASCENDING);
      expect(el.querySelectorAll('.empty-day')).toHaveLength(6);
      expect([...el.querySelectorAll('.week-label')].map((w) => w.textContent!.trim())).toEqual(['9 Nov', '16 Nov']);
    }
  });

  it('draws weeks as rows on a phone, the latest on top', () => {
    const { el, labels } = mount('xs');
    expect(el.querySelector('.weeks')!.classList).toContain('phone');
    expect(labels()).toEqual([ASCENDING[2], ASCENDING[3], ASCENDING[0], ASCENDING[1]]);
    expect([...el.querySelectorAll('.week-label')].map((w) => w.textContent!.trim())).toEqual(['16 Nov', '9 Nov']);
  });

  it('starts scrolled to the latest week, only from 640px', () => {
    vi.spyOn(HTMLElement.prototype, 'scrollWidth', 'get').mockReturnValue(900);
    const left = vi.spyOn(HTMLElement.prototype, 'scrollLeft', 'set');
    mount('lg');
    expect(left).toHaveBeenCalledWith(900);
    left.mockClear();
    mount('xs');
    expect(left).not.toHaveBeenCalled();
  });

  it('colours by step and repeats the sign as a glyph, with no totals in the cells', () => {
    const { buttons } = mount('lg');
    expect(buttons().map((b) => b.dataset['step'])).toEqual(['-2', '1', '0', '4']);
    expect(buttons().map((b) => b.textContent!.trim())).toEqual(['−', '+', '·', '+']);
  });

  it('states the cap in use and the weekend closes it does not draw', () => {
    const { el } = mount('lg');
    expect(el.querySelector('.legend')!.textContent).toContain('colour capped at ±3R (fixed scale)');
    expect(el.querySelector('.legend')!.textContent).toContain('1 weekend close day not drawn');
    const many = Array.from({ length: 20 }, (_, i) =>
      day(new Date(Date.UTC(2026, 9, 5 + Math.floor(i / 5) * 7 + (i % 5))).toISOString().slice(0, 10), 2.4));
    const capped = mount('lg', many, 20).el.querySelector('.legend')!.textContent!;
    expect(capped).toContain('colour capped at ±2.4R');
    expect(capped).not.toContain('weekend');
  });

  it('emits the day it was clicked on', () => {
    const { fixture, buttons } = mount('lg');
    const picked: DailyRDay[] = [];
    fixture.componentInstance.daySelected.subscribe((d) => picked.push(d));
    buttons()[3].click();
    expect(picked).toEqual([DAYS[3]]);
    expect(buttons().every((b) => b.type === 'button')).toBe(true);
  });

  it('is named, and carries every day in a hidden table, weekends included', () => {
    const { el } = mount('lg');
    const group = el.querySelector('[role="group"]')!;
    expect(group.getAttribute('aria-label')).toBe('Daily R, N=8, main ledger');
    const rows = [...el.querySelectorAll('table tbody tr')].map((r) => r.textContent!.replace(/\s+/g, ' ').trim());
    expect(rows).toHaveLength(5);
    expect(rows[4]).toBe('Sat 21 Nov +1.0R 1');
  });

  it('draws no grid for weekend-only or no closes, and still has the table', () => {
    const weekend = mount('lg', [day('2026-11-21', 1)]);
    expect([weekend.buttons().length, weekend.el.querySelector('.weeks')]).toEqual([0, null]);
    expect(weekend.el.querySelector('.legend')!.textContent).toContain('1 weekend close day not drawn');
    expect(weekend.el.querySelectorAll('table tbody tr')).toHaveLength(1);
    expect(mount('lg', []).el.querySelector('.weeks')).toBeNull();
  });

});

describe('sb-daily-r-heatmap sizes (Review Focus 3)', () => {
  const css = componentCss('app/ui/daily-r-heatmap.ts');

  it('gives cells 28px with a mouse and the 44px hit size elsewhere', () => {
    expect(ruleBody(css, ':host')).toContain('--cell: max(28px, var(--hit-min));');
    expect(css).toContain('grid-template-rows: auto repeat(5, var(--cell));');
    expect(ruleBody(css, '.weeks')).toContain('grid-auto-columns: minmax(var(--cell), max-content);');
  });

  it('puts five cells of at least 44px on a phone row and scrolls only its own box elsewhere', () => {
    expect(ruleBody(css, '.weeks.phone')).toContain('grid-template-columns: auto repeat(5, minmax(44px, 1fr));');
    expect(ruleBody(css, '.weeks.phone .day')).toContain('min-height: 44px;');
    expect(ruleBody(css, '.scroll')).toContain('overflow-x: auto;');
    expect(ruleBody(css, '.phone-grid')).not.toContain('overflow-x');
  });
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/daily-r-heatmap.spec.ts`
Expected: FAIL — `./daily-r-heatmap` does not exist.

- [ ] **Step 2: Implement the component**

Create `frontend/src/app/ui/daily-r-heatmap.ts`:

```ts
import {
  ChangeDetectionStrategy, Component, ElementRef, afterRenderEffect, computed, inject, input, output, viewChild,
} from '@angular/core';

import { DailyRDay } from '../api/models';
import { ViewportService } from './breakpoints';
import { signedR } from './chart/aggregate-caption';
import {
  capLegend, cellStep, colourCap, dayAriaLabel, dayLabel, weekLabel, weekRows, weekendCount, weekendNote,
} from './daily-r-grid';

/**
 * v255 §2.3 -- realised R by close day, for review and not as a scoreboard:
 * the cells carry a colour and a sign, never a total. Weeks run as columns
 * from 640px, inside their own scroller, and as rows on a phone, newest on
 * top. Each close day is a button.
 */
@Component({
  selector: 'sb-daily-r-heatmap',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './daily-r-heatmap.component.scss',
  template: `
    <div class="host">
      @if (weeks().length) {
        <div [class.frame]="!phone()" [class.phone-grid]="phone()">
          @if (!phone()) {
            <div class="weekdays" aria-hidden="true">
              <span></span>
              @for (name of names; track name) { <span>{{ name }}</span> }
            </div>
          }
          <div [class.scroll]="!phone()" #scroller>
            <div class="weeks" [class.phone]="phone()" role="group" [attr.aria-label]="label()">
              @if (phone()) {
                <span aria-hidden="true"></span>
                @for (name of names; track name) { <span class="weekday" aria-hidden="true">{{ name }}</span> }
              }
              @for (week of weeks(); track week.monday) {
                <span class="week-label" aria-hidden="true">{{ weekLabel(week.monday) }}</span>
                @for (day of week.days; track $index) {
                  @if (day) {
                    <button type="button" class="day" [attr.data-date]="day.date" [attr.data-step]="step(day)"
                            [attr.aria-label]="aria(day)" (click)="pick(day)"
                    ><span aria-hidden="true">{{ glyph(day) }}</span></button>
                  } @else {
                    <span class="empty-day" aria-hidden="true"></span>
                  }
                }
              }
            </div>
          </div>
        </div>
      }
      <p class="legend">
        <span class="ramp" aria-hidden="true">
          <span>−</span>
          @for (s of ramp; track s) { <span class="swatch" [attr.data-step]="s"></span> }
          <span>+</span>
        </span>
        <span>{{ legend() }}</span>
        @if (weekend(); as note) { <span>{{ note }}</span> }
      </p>
      <table class="sr-only">
        <caption>{{ label() }}</caption>
        <thead><tr><th scope="col">Close day</th><th scope="col">R</th><th scope="col">Trades</th></tr></thead>
        <tbody>
          @for (day of days(); track day.date) {
            <tr><th scope="row">{{ dayLabel(day.date) }} </th><td>{{ rText(day) }} </td><td>{{ day.n }}</td></tr>
          }
        </tbody>
      </table>
    </div>
  `,
})
export class DailyRHeatmap {
  readonly days = input.required<readonly DailyRDay[]>();
  readonly closingDays = input.required<number>();
  /** The accessible name and the hidden table's caption. */
  readonly label = input.required<string>();
  readonly daySelected = output<DailyRDay>();

  protected readonly phone = inject(ViewportService).isPhone;
  protected readonly names = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri'];
  protected readonly ramp = [-4, -3, -2, -1, 0, 1, 2, 3, 4];
  protected readonly weekLabel = weekLabel;
  protected readonly dayLabel = dayLabel;
  protected readonly aria = dayAriaLabel;

  private readonly rows = computed(() => weekRows(this.days()));
  protected readonly weeks = computed(() => (this.phone() ? [...this.rows()].reverse() : this.rows()));
  private readonly cap = computed(() => colourCap(this.days(), this.closingDays()));
  protected readonly legend = computed(() => capLegend(this.cap()));
  protected readonly weekend = computed(() => weekendNote(weekendCount(this.days())));

  private readonly scroller = viewChild<ElementRef<HTMLElement>>('scroller');

  constructor() {
    afterRenderEffect(() => {
      const box = this.scroller()?.nativeElement;
      this.rows();
      if (box && !this.phone()) box.scrollLeft = box.scrollWidth;
    });
  }

  protected step(day: DailyRDay): number {
    return cellStep(day.r, this.cap().cap);
  }

  protected glyph(day: DailyRDay): string {
    if (day.r === 0) return '·';
    return day.r > 0 ? '+' : '−';
  }

  protected rText(day: DailyRDay): string {
    return signedR(day.r, 1);
  }

  protected pick(day: DailyRDay): void {
    this.daySelected.emit(day);
  }
}
```

Create `frontend/src/app/ui/daily-r-heatmap.component.scss`:

```scss
@use 'sb' as *;

/* v255 §2.3: 28px cells with a mouse on a desktop; --hit-min is 44px on every
   touch or narrow screen. */
:host { --cell: max(28px, var(--hit-min)); display: block; min-width: 0; }

.host { position: relative; min-width: 0; }

.frame { display: flex; min-width: 0; gap: var(--space-4); }
.phone-grid { min-width: 0; }

/* The grid scrolls in its own box, never the page. */
.scroll { min-width: 0; overflow-x: auto; }

.weeks, .weekdays {
  display: grid;
  grid-template-rows: auto repeat(5, var(--cell));
  gap: var(--space-2);
  color: var(--text-muted);
  font-size: var(--text-micro);
}

.weeks { grid-auto-flow: column; grid-auto-columns: minmax(var(--cell), max-content); width: max-content; }
.weekdays { align-items: center; }
.week-label { white-space: nowrap; }

.weeks.phone {
  grid-auto-flow: row;
  grid-template-rows: none;
  grid-template-columns: auto repeat(5, minmax(44px, 1fr));
  width: 100%;
  align-items: center;
}

.weekday { text-align: center; }

.day, .empty-day { min-height: var(--cell); border-radius: var(--radius-sm); }
.empty-day { background: var(--surface); }

.day {
  min-width: 0;
  padding: 0;
  border: 1px solid var(--border);
  color: var(--text);
  font: inherit;
  cursor: pointer;
}

.day:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }
.weeks.phone .day { min-height: 44px; }

.day, .swatch { background: var(--surface-raised); }

@each $step, $mix in (1: 18%, 2: 36%, 3: 54%, 4: 72%) {
  [data-step='#{$step}'] { background: color-mix(in oklab, var(--pos) $mix, var(--surface)); }
  [data-step='-#{$step}'] { background: color-mix(in oklab, var(--neg) $mix, var(--surface)); }
}

.legend {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-4) var(--space-10);
  margin: var(--space-8) 0 0;
  color: var(--text-muted);
  font-size: var(--text-micro);
}

.ramp { display: inline-flex; align-items: center; gap: var(--space-2); }
.swatch { width: 12px; height: 12px; border-radius: var(--radius-sm); }

.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
```

`[data-step]` ties `.day` and `.swatch` on specificity and comes later, so it wins.

- [ ] **Step 3: Run the task's specs**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/daily-r-grid.spec.ts --include src/app/ui/daily-r-heatmap.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/radius.spec.ts --include src/app/ui/spacing.spec.ts --include src/app/ui/breakpoint-guard.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/scss-foundation.spec.ts`
Expected: PASS, 0 failed. A gate that flags a raw value in the new stylesheet is fixed with the token it names (the 28px and 44px sizes stay).

- [ ] **Step 4: Commit**

```bash
git add frontend/src/app/ui/daily-r-heatmap.ts frontend/src/app/ui/daily-r-heatmap.component.scss frontend/src/app/ui/daily-r-heatmap.spec.ts
git commit -m "feat(ui): sb-daily-r-heatmap -- weeks as columns, rows on a phone (V257-3b)"
```

### Task V257-3c: Heatmap keyboard and hover readout

**Model:** sonnet — one roving tab stop and a shared tooltip on a finished component.

**Files:**
- Modify: `frontend/src/app/ui/daily-r-heatmap.ts`
- Modify: `frontend/src/app/ui/daily-r-heatmap.spec.ts`

**Interfaces:**
- Consumes: V257-3 `moveIndex`, `dayLabel`, `signedR`; V257-3b's component; `ChartTooltip`, `HoverState`, `hoverPosition` (`ui/chart-tooltip.ts`).
- Produces: one tab stop per heatmap (`button.day[tabindex="0"]`, the latest day until a key or a click moves it); the value and trade count in `sb-chart-tooltip` on hover and focus. `daySelected` is unchanged.

Rules (spec §2.3):

- Only a day with closes is a button; a day without is an empty cell in the base surface. One tab stop: the arrow keys, Home and End move between days, so a year of days is not 250 Tab presses. The stop starts on the latest day.
- A day's value and its trade count appear only on hover and focus (and, from V257-4, in the activated day's panel).

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/ui/daily-r-heatmap.spec.ts`, inside `mount`, before its `return`:

```ts
  const press = (button: HTMLElement, key: string) => {
    const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true });
    button.dispatchEvent(event);
    fixture.detectChanges();
    return event;
  };
```

the return becomes `return { fixture, el, buttons, labels, press };`. Append inside `describe('sb-daily-r-heatmap (v255 §2.3)', …)`:

```ts
  it('is one tab stop on the latest day; the arrows move it and the focus', () => {
    const { buttons, press } = mount('lg');
    const stops = () => buttons().map((b) => b.tabIndex);
    expect(stops()).toEqual([-1, -1, -1, 0]);
    const focus = vi.spyOn(buttons()[2], 'focus');
    expect(press(buttons()[3], 'ArrowLeft').defaultPrevented).toBe(true);
    expect(stops()).toEqual([-1, -1, 0, -1]);
    expect(focus).toHaveBeenCalled();
    press(buttons()[2], 'Home');
    expect(stops()).toEqual([0, -1, -1, -1]);
    expect(press(buttons()[0], 'Enter').defaultPrevented).toBe(false);
  });

  it('keeps the latest day as the phone tab stop, though it is not last on the page', () => {
    expect(mount('xs').buttons().map((b) => b.tabIndex)).toEqual([-1, 0, -1, -1]);
  });

  it('shows the value and count on focus and hides them on blur', () => {
    const { fixture, el, buttons } = mount('lg');
    buttons()[3].dispatchEvent(new FocusEvent('focus'));
    fixture.detectChanges();
    const tip = el.querySelector('.tooltip')!.textContent!.replace(/\s+/g, ' ');
    expect(tip).toContain('Fri 20 Nov');
    expect(tip).toContain('+2.4R');
    expect(tip).toContain('3');
    buttons()[3].dispatchEvent(new FocusEvent('blur'));
    fixture.detectChanges();
    expect(el.querySelector('.tooltip')).toBeNull();
  });

  it('explains its keys to a screen reader', () => {
    const { el } = mount('lg');
    const help = el.querySelector('[role="group"]')!.getAttribute('aria-describedby');
    expect(el.querySelector(`#${help}`)!.textContent).toContain('Arrow keys move between days');
  });

  it('moves the tab stop to a clicked day', () => {
    const { fixture, buttons } = mount('lg');
    buttons()[0].click();
    fixture.detectChanges();
    expect(buttons().map((b) => b.tabIndex)).toEqual([0, -1, -1, -1]);
  });

  it('moves the tab stop back to the latest day when the days change', () => {
    const { fixture, buttons, press } = mount('lg');
    press(buttons()[3], 'Home');
    fixture.componentRef.setInput('days', DAYS.slice(0, 2));
    fixture.detectChanges();
    expect(buttons().map((b) => b.tabIndex)).toEqual([-1, 0]);
  });
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/daily-r-heatmap.spec.ts`
Expected: FAIL — every day is a tab stop; no `.tooltip`.

- [ ] **Step 2: Implement**

In `frontend/src/app/ui/daily-r-heatmap.ts`:

1. Add `linkedSignal`, `signal` and `viewChildren` to the `@angular/core` import, `moveIndex` to the `./daily-r-grid` import, `import { ChartTooltip, HoverState, hoverPosition } from './chart-tooltip';`, `imports: [ChartTooltip],` to the decorator, and `let nextId = 0;` below the imports. The class comment's last sentence becomes "Each close day is a button; the group is one tab stop."
2. In the template: `<div class="host">` becomes `<div class="host" #host>`; `.weeks` gains `[attr.aria-describedby]="helpId"`; the button becomes

```html
                    <button type="button" class="day" #cell [attr.data-date]="day.date" [attr.data-step]="step(day)"
                            [attr.aria-label]="aria(day)" [tabIndex]="day.date === active() ? 0 : -1"
                            (click)="pick(day)" (keydown)="onKey($event, day)"
                            (pointermove)="show($event, day, host)" (focus)="show($event, day, host)"
                            (pointerleave)="hover.set(null)" (blur)="hover.set(null)"
                    ><span aria-hidden="true">{{ glyph(day) }}</span></button>
```

as the last child of the `@if (weeks().length)` block:

```html
        <p class="sr-only" [id]="helpId">Arrow keys move between days, Home and End to the ends. Enter opens the day.</p>
```

and as the last child of `.host`:

```html
      <sb-chart-tooltip [state]="hover()" [hostWidth]="host.clientWidth" />
```

3. In the class, below `ramp`:

```ts
  protected readonly helpId = `sb-daily-r-help-${nextId++}`;
  protected readonly hover = signal<HoverState | null>(null);
  private readonly cells = viewChildren<ElementRef<HTMLButtonElement>>('cell');
```

below `weeks`:

```ts
  private readonly drawn = computed(() =>
    this.weeks().flatMap((week) => week.days).filter((d): d is DailyRDay => d !== null));
  private readonly latest = computed(() =>
    this.drawn().reduce((last, d) => (d.date > last ? d.date : last), ''));
  /** The one tab stop: the latest day until an arrow key moves it. */
  protected readonly active = linkedSignal<readonly DailyRDay[], string>({
    source: this.days,
    computation: () => this.latest(),
  });
```

`pick` becomes

```ts
  protected pick(day: DailyRDay): void {
    this.active.set(day.date);
    this.daySelected.emit(day);
  }
```

and below it:

```ts
  /** DOM order is reading order in both orientations. */
  protected onKey(event: KeyboardEvent, day: DailyRDay): void {
    const order = this.drawn();
    const target = moveIndex(event.key, order.indexOf(day), order.length);
    if (target === null) return;
    event.preventDefault();
    this.active.set(order[target].date);
    this.cells().find((c) => c.nativeElement.dataset['date'] === order[target].date)?.nativeElement.focus();
  }

  protected show(event: PointerEvent | FocusEvent, day: DailyRDay, host: HTMLElement): void {
    this.hover.set({
      ...hoverPosition(event, host), title: dayLabel(day.date),
      rows: [{ label: 'realised', value: signedR(day.r, 1) }, { label: 'trades', value: String(day.n) }],
    });
  }
```

- [ ] **Step 3: Run the task's specs**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/daily-r-heatmap.spec.ts --include src/app/ui/daily-r-grid.spec.ts --include src/app/ui/hit-area.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/app/ui/daily-r-heatmap.ts frontend/src/app/ui/daily-r-heatmap.spec.ts
git commit -m "feat(ui): heatmap is one tab stop with arrow keys and a value readout (V257-3c)"
```

### Task V257-3d: The daily-R panel on the overview

**Model:** sonnet — one new panel in an existing pattern; copy and states are fixed below.

**Files:**
- Modify: `frontend/src/app/workspaces/analytics/tabs/overview.ts`
- Modify: `frontend/src/app/workspaces/analytics/tabs/overview.spec.ts`
- Modify: `frontend/src/app/workspaces/analytics/tabs/overview-label-basis.spec.ts` (store stub)

**Interfaces:**
- Consumes: V257-3 `dailyRHeader`, `HEATMAP_CAPTION`; V257-3b `DailyRHeatmap`; V255-4 `AnalyticsStore.dailyR`, `dailyRError`, `reload('dailyR')`; V257-1b `emptyScopeText`, V257-2b `.chart-caption`.
- Produces: `OverviewTab` protected `dailyHeader: Signal<DailyRHeader | null>`; the panel `.daily-panel`. **`daySelected` stays unbound here**: V257-4 binds it on `<sb-daily-r-heatmap>` and puts its panel after it, inside the same `@if (dailyHeader(); as head)` branch. Until then a day button shows its value on hover and focus, and activating it opens nothing.

Rules (spec §2.3, §2.4): the caption is fixed copy; N, ledger, basis and `as of` sit above the grid. Empty is `days: []` (`n` 0). Weekend-only closes are not empty: the legend and the hidden table carry them. The panel spans both columns, as the variance band does.

- [ ] **Step 1: Write the failing tests**

In `overview.spec.ts`, add to `storeStub`'s `base`, and in `overview-label-basis.spec.ts` to the `AnalyticsStore` stub after its `rHistogram` line:

```ts
    dailyR: signal<unknown>(null), dailyRError: signal<string | null>(null),
```

and append to `overview.spec.ts`:

```ts
describe('OverviewTab daily R (v255 §2.3)', () => {
  beforeEach(() => TestBed.resetTestingModule());

  const DAYS = [
    { date: '2026-11-18', r: -1, n: 1, trades: [{ trade_id: 'a', ticker: 'AAPL', strategy: 'RSI', r: -1 }] },
    { date: '2026-11-20', r: 2.4, n: 3, trades: [] },
  ];
  const payload = (over: Record<string, unknown> = {}) =>
    ({ days: DAYS, closing_days: 2, skipped_n: 0, as_of: '2026-11-20', scope: { ledger: 'main' }, n: 40, ...over });
  const EMPTY = payload({ days: [], closing_days: 0, as_of: null, n: 0 });
  function panel(over: Record<string, unknown> = {}) {
    const { fixture, el } = render({ dailyR: signal(payload()), ...over });
    return { fixture, el: el.querySelector<HTMLElement>('.daily-panel')! };
  }

  it('draws the heatmap across both columns with its review caption', () => {
    const { el } = panel();
    expect(el.classList).toContain('wide');
    expect([...el.querySelectorAll('button.day')].map((b) => b.getAttribute('aria-label')))
      .toEqual(['Wed 18 Nov, −1.0R, 1 trade', 'Fri 20 Nov, +2.4R, 3 trades']);
    expect(el.textContent).toContain(
      'Realised R by close day. Open trades are not included; a close day is not the day the trade was taken.');
    expect(el.textContent!.toLowerCase()).not.toContain('streak');
  });

  it('states N, ledger, basis and the last close above the grid', () => {
    expect(panel().el.querySelector('.chart-caption')!.textContent).toContain(
      'N=40 · main ledger · realised, before tax; gross of fees · as of 20 Nov');
  });

  it('passes closing_days through, so the fixed scale holds below 20 of them', () => {
    expect(panel().el.querySelector('.legend')!.textContent).toContain('colour capped at ±3R (fixed scale)');
  });

  it('greys the caption below 30 trades, keeps the cells, and flags the weak ledger', () => {
    const { el } = panel({ dailyR: signal(payload({ n: 12, scope: { ledger: 'weak' } })) });
    expect(el.querySelector('.chart-caption')!.classList).toContain('thin');
    expect(el.querySelector('.chart-caption')!.textContent).toContain('N=12, too few trades to judge · weak ledger');
    expect(el.querySelector('.chart-caption')!.textContent).toContain('includes weak-ledger trades (unvalidated)');
    expect(el.querySelectorAll('button.day')).toHaveLength(2);
  });

  it('names the grid with its one-line summary', () => {
    expect(panel().el.querySelector('.weeks')!.getAttribute('aria-label')).toBe('Daily R, N=40, 2 close days, main ledger');
  });

  it('renders an empty scope as an answer', () => {
    const { el } = panel({ dailyR: signal(EMPTY) });
    expect(el.querySelector('sb-empty-state')!.textContent).toContain('No closed trades in this scope. Widen the dates or ledger.');
    expect(el.querySelector('sb-daily-r-heatmap, sb-panel-error, .chart-caption')).toBeNull();
  });

  it('keeps weekend-only closes out of the empty state', () => {
    const { el } = panel({ dailyR: signal(payload({ days: [{ ...DAYS[0], date: '2026-11-21' }], closing_days: 1, n: 1 })) });
    expect(el.querySelector('sb-empty-state')).toBeNull();
    expect(el.querySelector('.legend')!.textContent).toContain('1 weekend close day not drawn');
  });

  it('shows the figure skeleton while loading', () => {
    const { el } = panel({ dailyR: signal(null) });
    expect(el.querySelector('sb-async[aria-busy="true"] .shape-figure')).not.toBeNull();
    expect(el.querySelector('sb-empty-state, sb-daily-r-heatmap')).toBeNull();
  });

  it('retries only its own panel, with or without an older answer', () => {
    for (const dailyR of [signal<unknown>(null), signal<unknown>(payload())]) {
      TestBed.resetTestingModule();
      const reload = vi.fn();
      const { el } = panel({ dailyR, dailyRError: signal('boom'), reload });
      expect(el.querySelector('sb-daily-r-heatmap')).toBeNull();
      el.querySelector<HTMLButtonElement>('sb-panel-error .retry')!.click();
      expect(reload.mock.calls).toEqual([['dailyR']]);
    }
  });
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/tabs/overview.spec.ts`
Expected: FAIL — no `.daily-panel`.

- [ ] **Step 2: Add the panel**

In `frontend/src/app/workspaces/analytics/tabs/overview.ts`:

1. Add `import { HEATMAP_CAPTION, dailyRHeader } from '../../../ui/daily-r-grid';` and `import { DailyRHeatmap } from '../../../ui/daily-r-heatmap';`; add `DailyRHeatmap` to `imports`.
2. Directly before `<sb-variance-band-panel class="wide" />`:

```html
      <sb-panel class="wide daily-panel">
        <sb-panel-header title="Daily R" [hint]="dailyHint" />
        @if (store.dailyRError(); as error) {
          <sb-panel-error [message]="error" (retry)="store.reload('dailyR')" />
        } @else if (store.dailyR(); as daily) {
          @if (dailyHeader(); as head) {
            <p class="chart-caption" [class.thin]="head.smallN">
              <span class="num">{{ head.caption }}</span>
              <span class="ex-top">{{ heatmapCaption }}</span>
            </p>
            <sb-daily-r-heatmap [days]="daily.days" [closingDays]="daily.closing_days" [label]="head.summary" />
          } @else {
            <sb-empty-state [title]="emptyScopeText" reason="measured-zero" />
          }
        } @else {
          <sb-async shape="figure" [loading]="true" [emptyTitle]="emptyScopeText" emptyReason="measured-zero" />
        }
      </sb-panel>
```

(No `[n]` on the header: the caption states this panel's own N.)

3. In the class, below `isLossBin`:

```ts
  /** v255 §2.3: null while loading and for an empty scope. */
  protected readonly dailyHeader = computed(() => dailyRHeader(this.store.dailyR()));
  protected readonly heatmapCaption = HEATMAP_CAPTION;
  protected readonly dailyHint =
    'The summed R of the trades closed on each day (UTC date), over the scoped book. For review: one day says '
    + `little about the next. ${PERFORMANCE_CAVEAT}`;
```

- [ ] **Step 3: Run the task's specs**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/tabs/overview.spec.ts --include src/app/workspaces/analytics/tabs/overview-label-basis.spec.ts --include src/app/workspaces/analytics/analytics.spec.ts --include src/app/ui/daily-r-heatmap.spec.ts --include src/app/ui/async-coverage.spec.ts --include src/app/ui/hit-area.spec.ts --include src/app/ui/spacing.spec.ts --include src/app/workspaces/workspace-consistency.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/app/workspaces/analytics/tabs/overview.ts frontend/src/app/workspaces/analytics/tabs/overview.spec.ts \
  frontend/src/app/workspaces/analytics/tabs/overview-label-basis.spec.ts
git commit -m "feat(ui): daily-R heatmap panel on the Analytics overview (V257-3d)"
```
