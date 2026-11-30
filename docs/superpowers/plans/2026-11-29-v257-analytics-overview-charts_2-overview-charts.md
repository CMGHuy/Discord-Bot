# v257 — Analytics overview charts, part 2: equity and drawdown

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v255-chart-visualizations-design.md](../specs/2026-11-26-v255-chart-visualizations-design.md) (§2; §4's toolbar and fullscreen on the overview pair)
**Index:** [2026-11-29-v257-analytics-overview-charts_0-index.md](2026-11-29-v257-analytics-overview-charts_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff (4–10) apply to every task here.

Tasks, in file order: V257-1, V257-1b, V257-1c, V257-1d (V257-2 and V257-2b are in `_2b-r-distribution.md`, V257-3 to V257-3d in `_2c-daily-r.md`). The tree they start from has v252–v255 and V257-0 in it: `overview.component.scss`, `time-series.component.scss` and `histogram.component.scss` exist, and `overview.ts` has no `styles:` literal.

Part-2 decisions (inside the ledger, filled from the code):

- **States.** Each panel checks its error, then its payload: error → `sb-panel-error` with Retry (the Analytics contract `async-coverage.spec.ts` pins, and the same look as `sb-async`'s error); payload `null` → `sb-async shape="figure" [loading]="true"`; nothing in scope → `sb-empty-state` with `EMPTY_SCOPE_TEXT`; else the chart. An error replaces the chart even when an older payload exists: that payload may belong to the previous scope.
- **The ledger is named from the payload** (`payload.scope.ledger`), never from the scope bar, so the name cannot run ahead of the figures beside it.
- **Fullscreen label heads (Handoff 10): no second reveal, no heads of their own.** The fullscreen copies show data that was on screen a moment ago, so they keep the page charts' labels. Their draw keys (`Equity curve`, `Drawdown below the running high`) were spent by the page pair, and the copies appear at once.
- **Synced hover (spec §2.1)** does not exist today: `TimeScaleSync` links ranges only. V257-1c adds the crosshair to it.

### Task V257-1: Equity header figures and the halo on the latest point

**Model:** sonnet — one pure module and one input on an existing chart; every figure and rule is fixed below.

Split from the ledger row at 20 KB: V257-1b wires both into the overview, V257-1c adds the synced hover and V257-1d the toolbar and the fullscreen pair.

**Files:**
- Create: `frontend/src/app/workspaces/analytics/tabs/equity-header.ts`
- Create: `frontend/src/app/workspaces/analytics/tabs/equity-header.spec.ts`
- Modify: `frontend/src/app/ui/chart/time-series.ts`
- Modify (created by V252): `frontend/src/app/ui/chart/time-series.component.scss`
- Modify: `frontend/src/app/ui/chart/time-series.spec.ts`

**Interfaces:**
- Consumes: V255-4 `nCaption`, `isSmallN`, `ledgerLabel`, `signedR`, `WEAK_LEDGER_NOTE` (`ui/chart/aggregate-caption.ts`); V253-4 `MotionService.animate()`, `provideMotion(boolean)`; V253-12 `HALO_MS` (`ui/attention/attention.directive.ts`) and the global classes `att-new` (sets `--att-color`) and `att-halo`; V257-0's `.plot` draw-in.
- Produces: `interface EquityHeader {text: string; weakNote: string | null; smallN: boolean; summary: string}`; `equityHeader(points: readonly EquityCurvePoint[], streak: number | null, ledger: LedgerScope, n: number, currency: string): EquityHeader`; `maxDrawdownFigures(points): {r: number; money: number; pct: number | null} | null` (magnitudes, never negative); `peakToTrough(values: readonly number[]): number`; `TimeSeries.haloLast = input(false)`; `lastPointMoved(prev, next): boolean`.

Rules (spec §2.1, §2.4; Handoff 2, 8):

- R is `max(drawdown_r)`; money and percent are peak-to-trough of `cum_pnl` and `cum_pct` from a peak of 0 at the start of the range. Any null `cum_pct` drops the percent; it never prints 0%.
- The halo marks a point that **arrived**: the history before it is unchanged and the axis unit is the same. A first load, a unit toggle and a scope change never halo. No halo when `animate()` is false.
- The chart uses v253's global classes and not `[sbAttention]`, which would append a chip and take a slot of the row halo queue. It writes no glow CSS of its own.

- [ ] **Step 1: Write the failing header test**

Create `frontend/src/app/workspaces/analytics/tabs/equity-header.spec.ts`:

```ts
import { describe, expect, it } from 'vitest';

import { EquityCurvePoint } from '../../../api/models';
import { equityHeader, maxDrawdownFigures, peakToTrough } from './equity-header';

const point = (over: Partial<EquityCurvePoint>): EquityCurvePoint =>
  ({ date: '2026-08-01', cum_r: 0, drawdown_r: 0, cum_pnl: 0, cum_pct: 0, ...over });
const CURVE = [
  point({ drawdown_r: 0, cum_pnl: 2000, cum_pct: 8 }),
  point({ date: '2026-08-02', drawdown_r: 4.1, cum_pnl: 770, cum_pct: 3.1 }),
  point({ date: '2026-08-03', drawdown_r: 1, cum_pnl: 1900, cum_pct: 7.6 }),
];

describe('peakToTrough (Handoff 8)', () => {
  it('measures the largest fall, from a peak of zero before the first close', () => {
    expect(peakToTrough([2000, 770, 1900])).toBe(1230);
    expect(peakToTrough([-30])).toBe(30);
    expect(peakToTrough([10, 20])).toBe(0);
    expect(peakToTrough([])).toBe(0);
  });
});

describe('maxDrawdownFigures', () => {
  it('reads R from drawdown_r, money and percent from their own curves', () => {
    const figures = maxDrawdownFigures(CURVE)!;
    expect([figures.r, figures.money]).toEqual([4.1, 1230]);
    expect(figures.pct).toBeCloseTo(4.9, 6);
  });

  it('drops the percent when any point has none, and answers null for no points', () => {
    expect(maxDrawdownFigures([...CURVE, point({ cum_pct: null })])!.pct).toBeNull();
    expect(maxDrawdownFigures([])).toBeNull();
  });
});

describe('equityHeader (v255 §2.1, §2.4)', () => {
  it('reads R, money, percent, streak, N and ledger on one line', () => {
    const header = equityHeader(CURVE, 6, 'main', 782, '$');
    expect(header).toEqual({
      text: 'max DD −4.1R (1,230 $ · 4.9%) · longest losing streak 6 · N=782 · main ledger',
      weakNote: null, smallN: false,
      summary: 'Equity curve, N=782, max drawdown −4.1R',
    });
    expect(header.text).not.toContain('-');
  });

  it('flags the weak ledger, alone or included', () => {
    for (const ledger of ['weak', 'both'] as const) {
      expect(equityHeader(CURVE, 6, ledger, 782, '$').weakNote).toBe('includes weak-ledger trades (unvalidated)');
    }
    expect(equityHeader(CURVE, 6, 'both', 782, '$').text).toContain('main + weak ledgers');
  });

  it('says too few to judge below 30, not at 30', () => {
    const thin = equityHeader(CURVE, 6, 'main', 12, '$');
    expect([thin.smallN, thin.text.includes('N=12, too few trades to judge')]).toEqual([true, true]);
    expect(equityHeader(CURVE, 6, 'main', 29, '$').smallN).toBe(true);
    expect(equityHeader(CURVE, 6, 'main', 30, '$').smallN).toBe(false);
  });

  it('prints a plain zero drawdown, a dash for an unknown streak and no percent it does not have', () => {
    const header = equityHeader([point({ cum_pnl: 70, cum_pct: null })], null, 'main', 1, '$');
    expect(header.text).toBe('max DD 0.0R (0 $) · longest losing streak — · N=1, too few trades to judge · main ledger');
  });

  it('has no drawdown to state for no points', () => {
    expect(equityHeader([], null, 'main', 0, '$').summary).toBe('Equity curve, N=0');
  });
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/tabs/equity-header.spec.ts`
Expected: FAIL — `./equity-header` does not exist.

- [ ] **Step 2: Implement the header module**

Create `frontend/src/app/workspaces/analytics/tabs/equity-header.ts`:

```ts
import { EquityCurvePoint, LedgerScope } from '../../../api/models';
import { WEAK_LEDGER_NOTE, isSmallN, ledgerLabel, nCaption, signedR } from '../../../ui/chart/aggregate-caption';
import { ABSENT, amount, fixed } from '../../../ui/format';

/**
 * v255 §2.1 -- the line above the equity and drawdown panes. R comes from the
 * server's `drawdown_r`; money and percent are the largest fall of `cum_pnl`
 * and `cum_pct` (the percent of the balance at the start of the range). They
 * are three measures of one book, not one converted three ways: a trade risks
 * about 2% of the balance at its own sizing time, so fills, capped sizes and
 * balance drift pull them apart (the panel hint says so).
 */
export interface EquityHeader {
  text: string;
  weakNote: string | null;
  smallN: boolean;
  summary: string;
}

export interface DrawdownFigures {
  r: number;
  money: number;
  pct: number | null;
}

/** Largest fall below the running high; the curve starts at 0 before the first close. */
export function peakToTrough(values: readonly number[]): number {
  let peak = 0;
  let worst = 0;
  for (const value of values) {
    peak = Math.max(peak, value);
    worst = Math.max(worst, peak - value);
  }
  return worst;
}

/** Magnitudes, never negative; null with no points. */
export function maxDrawdownFigures(points: readonly EquityCurvePoint[]): DrawdownFigures | null {
  if (!points.length) return null;
  const pcts = points.map((p) => p.cum_pct).filter((v): v is number => typeof v === 'number');
  return {
    r: Math.max(...points.map((p) => p.drawdown_r)),
    money: peakToTrough(points.map((p) => p.cum_pnl)),
    pct: pcts.length === points.length ? peakToTrough(pcts) : null,
  };
}

function drawdownText(figures: DrawdownFigures | null, currency: string): string {
  if (!figures) return `max DD ${ABSENT}`;
  const money = amount(figures.money, currency, 0);
  const basis = figures.pct === null ? money : `${money} · ${fixed(figures.pct, 1)}%`;
  return `max DD ${signedR(-figures.r, 1)} (${basis})`;
}

export function equityHeader(
  points: readonly EquityCurvePoint[], streak: number | null, ledger: LedgerScope, n: number, currency: string,
): EquityHeader {
  const figures = maxDrawdownFigures(points);
  const head = `Equity curve, N=${n.toLocaleString('en-US')}`;
  return {
    text: [
      drawdownText(figures, currency), `longest losing streak ${streak ?? ABSENT}`, nCaption(n), ledgerLabel(ledger),
    ].join(' · '),
    weakNote: ledger === 'main' ? null : WEAK_LEDGER_NOTE,
    smallN: isSmallN(n),
    summary: figures ? `${head}, max drawdown ${signedR(-figures.r, 1)}` : head,
  };
}
```

Run the Step 1 command. Expected: PASS.

- [ ] **Step 3: Write the failing halo tests**

In `frontend/src/app/ui/chart/time-series.spec.ts`, add `Coordinate` to the `lightweight-charts` type import and `lastPointMoved` to the `./time-series` import, and append:

```ts
describe('lastPointMoved (v255 §2.1)', () => {
  const row = (time: string, value: number) => ({ time, value });
  const base = [row('2026-10-01', 1), row('2026-10-02', 2)];

  it('is true for a new day and for a new close on the last day', () => {
    expect(lastPointMoved(base, [...base, row('2026-10-05', 3)])).toBe(true);
    expect(lastPointMoved(base, [base[0], row('2026-10-02', 2.5)])).toBe(true);
  });

  it('is false for a first load, an equal refetch, a rewritten history and a shorter curve', () => {
    expect(lastPointMoved([], base)).toBe(false);
    expect(lastPointMoved(base, [...base])).toBe(false);
    expect(lastPointMoved(base, [row('2026-10-01', 9), row('2026-10-02', 2.5)])).toBe(false);
    expect(lastPointMoved(base, [row('2026-10-02', 2), row('2026-10-05', 3)])).toBe(false);
    expect(lastPointMoved(base, [base[0]])).toBe(false);
    expect(lastPointMoved(base, [])).toBe(false);
  });
});

describe('sb-time-series halo on the latest point (v255 §2.1)', () => {
  const frame = () => new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
  const NEXT: TimeSeriesPoint[] = [...EQUITY, { time: '2026-10-06', value: 10 }];

  function create(animate: boolean, haloLast: boolean) {
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), provideMotion(animate),
        { provide: THEME_STORAGE, useValue: { get: () => 'graphite', set: () => {} } }],
    });
    const fixture = TestBed.createComponent(TimeSeries);
    fixture.componentRef.setInput('kind', 'area');
    fixture.componentRef.setInput('points', EQUITY);
    fixture.componentRef.setInput('label', 'Equity curve');
    fixture.componentRef.setInput('haloLast', haloLast);
    fixture.detectChanges();
    vi.spyOn(inside(fixture).chart!.timeScale(), 'timeToCoordinate').mockReturnValue(120 as Coordinate);
    vi.spyOn(inside(fixture).series!, 'priceToCoordinate').mockReturnValue(40 as Coordinate);
    return fixture;
  }
  const halo = (fixture: ComponentFixture<TimeSeries>) =>
    (fixture.nativeElement as HTMLElement).querySelector<HTMLElement>('.halo-point');
  async function update(fixture: ComponentFixture<TimeSeries>, points: TimeSeriesPoint[]) {
    set(fixture, 'points', points);
    await frame();
    fixture.detectChanges();
  }

  it('haloes the point that arrived, at its coordinates, and rests when the animation ends', async () => {
    const fixture = create(true, true);
    expect(halo(fixture)).toBeNull();
    await update(fixture, NEXT);
    expect([halo(fixture)!.style.left, halo(fixture)!.style.top]).toEqual(['120px', '40px']);
    expect([...halo(fixture)!.classList]).toEqual(expect.arrayContaining(['att-new', 'att-halo']));
    expect(halo(fixture)!.getAttribute('aria-hidden')).toBe('true');
    halo(fixture)!.dispatchEvent(new Event('animationend'));
    fixture.detectChanges();
    expect(halo(fixture)).toBeNull();
  });

  it('stays still under reduced motion, when off, and on an equal refetch', async () => {
    const still = create(false, true);
    await update(still, NEXT);
    expect(halo(still)).toBeNull();
    TestBed.resetTestingModule();
    const off = create(true, false);
    await update(off, NEXT);
    expect(halo(off)).toBeNull();
    TestBed.resetTestingModule();
    const same = create(true, true);
    await update(same, [...EQUITY]);
    expect(halo(same)).toBeNull();
  });

  it('never haloes a unit toggle, even on a one-day curve', async () => {
    const fixture = create(true, true);
    set(fixture, 'points', [{ time: '2026-10-01', value: 1 }]);
    fixture.componentRef.setInput('valueFormat', 'pct');
    await update(fixture, [{ time: '2026-10-01', value: 0.7 }]);
    expect(halo(fixture)).toBeNull();
  });

  it('draws nothing while the point has no coordinate', async () => {
    const fixture = create(true, true);
    vi.spyOn(inside(fixture).series!, 'priceToCoordinate').mockReturnValue(null);
    await update(fixture, NEXT);
    expect(halo(fixture)).toBeNull();
  });
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/time-series.spec.ts`
Expected: FAIL — no `lastPointMoved`, no `haloLast`.

- [ ] **Step 4: Implement the halo**

In `frontend/src/app/ui/chart/time-series.ts`:

1. Add `signal` to the `@angular/core` import, `import { HALO_MS } from '../attention/attention.directive';` and `import { MotionService } from '../motion/motion.service';`.
2. Below `rows(…)`:

```ts
const rowValue = (row: Row): number => ('close' in row ? row.close : row.value);
const sameRow = (a: Row, b: Row): boolean => a.time === b.time && rowValue(a) === rowValue(b);

/** v255 §2.1: the latest point arrived -- a new day, or a new close on the
 *  last day, over an unchanged history. A first load, a scope change and a
 *  unit toggle rewrite the history and are not arrivals. */
export function lastPointMoved(prev: readonly Row[], next: readonly Row[]): boolean {
  const head = prev.length - 1;
  if (head < 0 || next.length < prev.length) return false;
  if (!prev.slice(0, head).every((row, i) => sameRow(row, next[i]))) return false;
  if (prev[head].time !== next[head].time) return false;
  return next.length > prev.length || !sameRow(prev[head], next[head]);
}
```

3. In the template, after the `.plot` element:

```html
@if (halo(); as at) {
  <span class="halo-point att-new att-halo" aria-hidden="true" [style.left.px]="at.x" [style.top.px]="at.y"
        (animationend)="endHalo()"></span>
}
```

4. In the class, below `sync`:

```ts
  /** v255 §2.1: v253's halo on the latest point when it changes. */
  readonly haloLast = input(false);
```

below `releaseSync` (above the constructor: the effects read these):

```ts
  private readonly motion = inject(MotionService);
  protected readonly halo = signal<{ x: number; y: number } | null>(null);
  private drawn: readonly Row[] = [];
  private drawnFormat: TimeSeriesFormat | null = null;
  private haloing = false;
  private haloTimer: ReturnType<typeof setTimeout> | undefined;

  /** Follows the point through a resize, a pan and a zoom. */
  private readonly placeHalo = (): void => {
    const last = this.drawn.at(-1);
    if (!this.haloing || !this.chart || !this.series || !last) return this.halo.set(null);
    const x = this.chart.timeScale().timeToCoordinate(last.time);
    const y = this.series.priceToCoordinate(rowValue(last));
    this.halo.set(x === null || y === null ? null : { x, y });
  };
```

5. In `build`, directly after `this.observe(element);` add `this.chart.timeScale().subscribeVisibleLogicalRangeChange(this.placeHalo);`. Replace `render` and add the three methods below it:

```ts
  private render(data: Row[]): void {
    if (!this.chart || !this.series) return;
    const moved = this.arrived(data);
    this.series.setData(data);
    this.count = data.length;
    this.restyle();
    this.pendingFit = true;
    this.resize(this.height());
    if (moved) this.startHalo();
  }

  /** Remembers what is drawn; true when the halo is due. */
  private arrived(data: Row[]): boolean {
    const format = this.valueFormat();
    const moved = format === this.drawnFormat && lastPointMoved(this.drawn, data);
    this.drawn = data;
    this.drawnFormat = format;
    return moved && this.haloLast() && this.motion.animate();
  }

  private startHalo(): void {
    this.endHalo();
    this.haloing = true;
    this.haloTimer = setTimeout(() => this.endHalo(), HALO_MS);
    // The price scale settles on the next paint; the point has no place before it.
    requestAnimationFrame(this.placeHalo);
  }

  protected endHalo(): void {
    this.haloing = false;
    clearTimeout(this.haloTimer);
    this.halo.set(null);
  }
```

6. In `resize`, the last line becomes `if (this.haloing) this.placeHalo();` after the existing `if`. In `teardown`, first two lines: `clearTimeout(this.haloTimer);` and `this.haloing = false;`.

Append to `frontend/src/app/ui/chart/time-series.component.scss`:

```scss
/* v255 §2.1: the latest point; styles/_motion.scss owns the halo and its colour. */
.halo-point {
  position: absolute;
  z-index: 3;
  width: 8px;
  height: 8px;
  border-radius: var(--pill-radius);
  background: var(--att-color);
  pointer-events: none;
  transform: translate(-50%, -50%);
}
```

- [ ] **Step 5: Run the task's specs**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/tabs/equity-header.spec.ts --include src/app/ui/chart/time-series.spec.ts --include src/app/workspaces/analytics/tabs/overview.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/radius.spec.ts --include src/app/ui/spacing.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/chart/time-series.ts frontend/src/app/ui/chart/time-series.component.scss frontend/src/app/ui/chart/time-series.spec.ts
git commit -m "feat(ui): sb-time-series haloes a point that arrived (V257-1)"
git add frontend/src/app/workspaces/analytics/tabs/equity-header.ts frontend/src/app/workspaces/analytics/tabs/equity-header.spec.ts
git commit -m "feat(ui): equity header figures: drawdown in R, money and percent, streak, N, ledger (V257-1)"
```

### Task V257-1b: The equity panel reads the header, with loading, error and empty states

**Model:** sonnet — template and computed changes in one tab, with every changed test case written out.

**Files:**
- Modify: `frontend/src/app/workspaces/analytics/tabs/overview.ts`
- Modify (created by V252): `frontend/src/app/workspaces/analytics/tabs/overview.component.scss`
- Modify: `frontend/src/app/workspaces/analytics/tabs/overview.spec.ts`

**Interfaces:**
- Consumes: V257-1 `equityHeader`, `maxDrawdownFigures`, `TimeSeries.haloLast`; V255-4 `EMPTY_SCOPE_TEXT`; V253-8 `sb-async` (`shape` required).
- Produces: `OverviewTab` protected `header: Signal<EquityHeader>`, protected `emptyScopeText`; exported `EQUITY_DRAWDOWN_ABOUT`; overview classes `.equity-bar`, `.equity-head`, `.thin`, `.weak-note` (V257-1d puts the toolbar in `.equity-bar`; V257-2b and V257-3d reuse `.thin`).

Rules (spec §2.1, §2.4; Handoff 4, 8): the header line replaces `.pane-facts`, so each figure is stated once; the Drawdown pane keeps its title. Only the equity curve haloes. The chart's accessible name is the one-line summary plus the unit, and its head before the first comma stays `Equity curve` (V257-0's draw key).

- [ ] **Step 1: Write the failing overview tests**

In `frontend/src/app/workspaces/analytics/tabs/overview.spec.ts`: add `vi` to the `vitest` import and `amount` to the `../../../ui/format` import (`money` stays: the tile case reads it). Replace the `paneFacts` helper with

```ts
/** The equity header line, whitespace collapsed. */
function equityHead(el: HTMLElement): string {
  return el.querySelector('.equity-head .figures')?.textContent?.replace(/\s+/g, ' ').trim() ?? '';
}
```

In `describe('OverviewTab equity and drawdown on sb-time-series (v246 §A3)')` replace the five cases from `names each canvas for assistive technology, in the selected unit` to the end of the describe with:

```ts
  it('names each canvas for assistive technology, in the selected unit', () => {
    const [equity, drawdown] = timeSeries(render({ unit: signal('money') }).fixture);
    expect(equity.label()).toBe('Equity curve, N=2, max drawdown −0.5R, cumulative $ per closed trade');
    expect(drawdown.label()).toBe(DRAWDOWN_CHART_LABEL);
  });

  it('heads the panes with drawdown in R, money and percent, the streak, N and ledger (v255 §2.1)', () => {
    const performance = storeStub().performance();
    const { el } = render({ performance: signal({
      ...performance,
      streaks: { current: 1, current_kind: 'loss', best_win_streak: 3, worst_loss_streak: 4 },
    }) });
    // cum_pnl 70 -> 40 and cum_pct 0.7 -> 0.4: one fall, three bases.
    expect(equityHead(el)).toBe(
      `max DD −0.5R (${amount(30, '$', 0)} · 0.3%) · longest losing streak 4 · N=2, too few trades to judge · main ledger`);
    expect(el.querySelector('.pane-facts')).toBeNull();
    expect(el.querySelector('.pane-label')!.textContent).toBe('Drawdown');
  });

  it.each([
    { label: 'one close', cumulative: [-30] },
    { label: 'two closes', cumulative: [-10, -30] },
  ])('measures drawdown from the start of the range with $label', ({ cumulative }) => {
    const points = cumulative.map((cum_pnl, i) => ({
      date: `2026-08-0${i + 1}`, cum_r: cum_pnl / 30, drawdown_r: -cum_pnl / 30, cum_pnl, cum_pct: cum_pnl / 100,
    }));
    const { el, fixture } = render({ equityCurve: signal({
      points, points_n: points.length, as_of: points.at(-1)!.date, scope: {}, n: points.length,
    }) });
    expect(equityHead(el)).toContain(`max DD −1.0R (${amount(30, '$', 0)} · 0.3%)`);
    const tile = fixture.componentInstance.kpiTiles().find((item) => item.label === ANALYTICS_DRAWDOWN_LABEL);
    expect(tile?.money).toBe(money(-30, '$'));
  });

  it('shows a dash for a streak the payload does not carry, and a plain zero drawdown', () => {
    const { el } = render({ equityCurve: signal({
      points: [{ date: '2026-08-01', cum_r: 1, drawdown_r: 0, cum_pnl: 70, cum_pct: 0.7 },
               { date: '2026-08-02', cum_r: 2, drawdown_r: 0, cum_pnl: 90, cum_pct: 0.9 }],
      points_n: 2, as_of: '2026-08-02', scope: {}, n: 2,
    }) });
    expect(equityHead(el)).toBe(
      'max DD 0.0R (0 $ · 0.0%) · longest losing streak — · N=2, too few trades to judge · main ledger');
    expect(equityHead(el)).not.toContain('−');
  });

  it('keeps the empty state and draws no chart when the scope has no closed trades', () => {
    const { fixture, el } = render({ equityCurve: signal({ points: [], points_n: 0, as_of: null, scope: {}, n: 0 }) });
    expect(timeSeries(fixture)).toHaveLength(0);
    expect(el.textContent).toContain('No closed trades in this scope. Widen the dates or ledger.');
    expect(el.querySelector('.equity-head')).toBeNull();
  });

  const curve = (points_n: number, ledger: string) => signal({
    ...storeStub().equityCurve(), points_n, scope: { ledger },
  });

  it('greys the judgement below 30 trades and still draws both panes', () => {
    const thin = render({ equityCurve: curve(29, 'main') });
    expect(thin.el.querySelector('.equity-head')!.classList).toContain('thin');
    expect(timeSeries(thin.fixture)).toHaveLength(2);
    TestBed.resetTestingModule();
    expect(render({ equityCurve: curve(30, 'main') }).el.querySelector('.equity-head')!.classList).not.toContain('thin');
  });

  it('names the payload ledger and flags weak trades only when they are in it', () => {
    const both = render({ equityCurve: curve(40, 'both') }).el;
    expect(both.querySelector('.equity-head .weak-note')!.textContent).toContain('includes weak-ledger trades (unvalidated)');
    expect(equityHead(both)).toContain('main + weak ledgers');
    TestBed.resetTestingModule();
    expect(render({ equityCurve: curve(40, 'main') }).el.querySelector('.equity-head .weak-note')).toBeNull();
  });

  it('haloes the equity curve only, never the drawdown pane', () => {
    expect(timeSeries(render().fixture).map((chart) => chart.haloLast())).toEqual([true, false]);
  });

  it('shows the figure skeleton, not the empty text, before the first answer', () => {
    const { fixture, el } = render({ equityCurve: signal(null) });
    expect(el.querySelector('.equity-panel sb-async[aria-busy="true"] .shape-figure')).not.toBeNull();
    expect(timeSeries(fixture)).toHaveLength(0);
    expect(el.querySelector('.equity-panel sb-empty-state')).toBeNull();
  });

  it('retries the equity curve from its error, with or without an older answer', () => {
    for (const equityCurve of [signal(null), curve(40, 'main')]) {
      TestBed.resetTestingModule();
      const reload = vi.fn();
      const { fixture, el } = render({ equityCurve, equityCurveError: signal('boom'), reload });
      expect(timeSeries(fixture)).toHaveLength(0);
      el.querySelector<HTMLButtonElement>('.equity-panel sb-panel-error .retry')!.click();
      expect(reload).toHaveBeenCalledWith('equityCurve');
    }
  });

  it('explains in the hint why R, money and percent differ (Handoff 8)', () => {
    const text = hintText(render().fixture, 'Equity definition');
    expect(text).toContain('about 2% of the balance');
    expect(text).toContain('balance at the start of the range');
    expect(text.split(PERFORMANCE_CAVEAT)).toHaveLength(2);
  });
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/tabs/overview.spec.ts`
Expected: FAIL — no `.equity-head`, no `.equity-panel`.

- [ ] **Step 2: Wire the overview**

In `frontend/src/app/workspaces/analytics/tabs/overview.ts`:

1. Imports: `import { EMPTY_SCOPE_TEXT } from '../../../ui/chart/aggregate-caption';`, `import { Async } from '../../../ui/async';`, `import { equityHeader, maxDrawdownFigures } from './equity-header';`; add `Async` to the component's `imports`. Delete the module function `maxDrawdown` and its comment.
2. Add above `@Component`:

```ts
/** Handoff 8: why the header's three figures are not one figure converted. */
export const EQUITY_DRAWDOWN_ABOUT =
  'Max DD is the largest fall below the running high: in R, in account money, and as a percent of the balance '
  + 'at the start of the range. A trade risks about 2% of the balance when it is sized, so the three differ by '
  + 'fills, smaller capped sizes and balance drift. N is the closed trades on the curve.';
```

3. In `equityHint`, the last line ``+ `to the next. ${PERFORMANCE_CAVEAT}`);`` becomes

```ts
    + `to the next. ${EQUITY_DRAWDOWN_ABOUT} ${PERFORMANCE_CAVEAT}`);
```

4. The Equity panel's opening tag becomes `<sb-panel class="equity-panel">`. Replace everything in it from `} @else if (!points().length) {` to the closing `}` before `<p class="benchmark-link-row">` with:

```html
        } @else if (store.equityCurve() === null) {
          <sb-async shape="figure" [loading]="true" [emptyTitle]="emptyScopeText" emptyReason="measured-zero" />
        } @else if (!points().length) {
          <sb-empty-state [title]="emptyScopeText" reason="measured-zero" />
        } @else {
          <div class="equity-bar">
            <div class="equity-head" [class.thin]="header().smallN">
              <p class="figures num">{{ header().text }}</p>
              @if (header().weakNote; as note) { <p class="weak-note">{{ note }}</p> }
            </div>
          </div>
          <sb-time-series kind="area" [points]="equityPoints()" [valueFormat]="equityFormat()" [height]="200"
            [label]="equityLabel()" [sync]="timeSync" [haloLast]="true" />
          <div class="pane-head"><h4 class="pane-label">Drawdown</h4></div>
          <sb-time-series kind="baseline" [points]="drawdownPoints()" valueFormat="r" [height]="120"
            [label]="drawdownLabel" [sync]="timeSync" />
        }
```

5. In the class: delete `maxDrawdownText` and `lossStreakText`; `maxDrawdownMoney` (with its comment's last clause reduced to "the Max drawdown tile's money line") and `equityLabel` become

```ts
  private readonly maxDrawdownMoney = computed(() => maxDrawdownFigures(this.points())?.money ?? null);
```

```ts
  protected readonly emptyScopeText = EMPTY_SCOPE_TEXT;
  /** v255 §2.1: the line over the pair. The ledger is the payload's own, so
   *  it never names a scope whose figures have not arrived. */
  protected readonly header = computed(() => {
    const curve = this.store.equityCurve();
    const streak = this.store.performance()?.streaks?.worst_loss_streak;
    return equityHeader(this.points(), typeof streak === 'number' ? streak : null,
      curve?.scope.ledger ?? 'main', curve?.points_n ?? 0, this.connection.currency());
  });
  /** The head before the first comma keys the draw-in (V257-0): keep it fixed. */
  protected readonly equityLabel = computed(() =>
    `${this.header().summary}, cumulative ${this.unitLabelText()} per closed trade`);
```

In `frontend/src/app/workspaces/analytics/tabs/overview.component.scss`, delete the two `.pane-facts` rules, cut the comment above `.pane-head` to `/* v246 §A3: the drawdown pane's own title. */`, and add before the file's phone block:

```scss
/* v255 §2.1: the figures wrap; the judgement greys below 30 trades (§2.4). */
.equity-bar { display: flex; align-items: flex-start; justify-content: space-between; gap: var(--space-8); min-width: 0; }
.equity-head { flex: 1 1 auto; min-width: 0; color: var(--text); font-size: var(--text-chip); }
.equity-head p { margin: 0; overflow-wrap: anywhere; }
.thin { color: var(--text-muted); }
.weak-note { margin: 0; color: var(--warn); font-size: var(--text-chip); }
```

`.thin` comes after `.equity-head` in the file, so it wins at equal specificity.

- [ ] **Step 3: Run the task's specs**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/tabs/overview.spec.ts --include src/app/workspaces/analytics/tabs/overview-label-basis.spec.ts --include src/app/workspaces/analytics/analytics.spec.ts --include src/app/ui/async-coverage.spec.ts --include src/app/ui/breakpoint-guard.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/spacing.spec.ts --include src/app/workspaces/workspace-consistency.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/app/workspaces/analytics/tabs/overview.ts frontend/src/app/workspaces/analytics/tabs/overview.component.scss \
  frontend/src/app/workspaces/analytics/tabs/overview.spec.ts
git commit -m "feat(ui): equity panel header, summary, halo and loading, error, empty states (V257-1b)"
```

### Task V257-1c: Synced hover across the equity and drawdown panes

**Model:** sonnet — extends a 50-line sync class; the echo trap is decided below.

**Files:**
- Modify: `frontend/src/app/ui/chart/time-scale-sync.ts`
- Modify: `frontend/src/app/ui/chart/time-scale-sync.spec.ts`
- Modify: `frontend/src/app/ui/chart/time-series.ts`
- Modify: `frontend/src/app/ui/chart/time-series.spec.ts`

**Interfaces:**
- Consumes: `TimeScaleSync.register` and `TimeSeries.link` as they are; V257-1's `TimeSeries`.
- Produces: `TimeScaleSync.registerCrosshair(chart: IChartApi, series: () => ISeriesApi<SeriesType> | null): () => void`. Every pair bound to one sync shares its crosshair from now on; `overview.ts` needs no change.

Rules (spec §2.1 "Hover is synced across both panes"): the follower's crosshair sits on its own value at the same bar; a chart with no bar there clears. `setCrosshairPosition` makes the follower report a move of its own, so the group drops any report that comes while it is pointing, and any later report of the time it already points at.

- [ ] **Step 1: Write the failing sync tests**

Append to `frontend/src/app/ui/chart/time-scale-sync.spec.ts` (add `ISeriesApi, MouseEventParams, SeriesType` to its type import):

```ts
/** A chart reduced to its crosshair; setting it reports a move at once, the worst case for echoes. */
function fakeCrosshair(values: Record<number, number>) {
  let handlers: ((p: MouseEventParams) => void)[] = [];
  const move = (time?: string, logical?: number) =>
    handlers.forEach((h) => h({ time, logical, seriesData: new Map() } as unknown as MouseEventParams));
  const chart = {
    subscribeCrosshairMove: (h: (p: MouseEventParams) => void) => { handlers.push(h); },
    unsubscribeCrosshairMove: (h: (p: MouseEventParams) => void) => { handlers = handlers.filter((x) => x !== h); },
    setCrosshairPosition: vi.fn((_price: number, time: string) => move(time, 0)),
    clearCrosshairPosition: vi.fn(() => move()),
  };
  const series = {
    dataByIndex: (i: number) => (i in values ? { time: 'x', value: values[i] } : null),
  } as unknown as ISeriesApi<SeriesType>;
  return { chart, api: chart as unknown as IChartApi, series, move, listeners: () => handlers.length };
}

describe('TimeScaleSync crosshair (v255 §2.1)', () => {
  function pair() {
    const sync = new TimeScaleSync();
    const [a, b] = [fakeCrosshair({ 0: 1, 1: 2 }), fakeCrosshair({ 0: -0.5, 1: -1 })];
    const release = sync.registerCrosshair(a.api, () => a.series);
    sync.registerCrosshair(b.api, () => b.series);
    return { a, b, release };
  }

  it('points the other chart at the same day, on its own value, with no echo back', () => {
    const { a, b } = pair();
    a.move('2026-08-02', 1);
    expect(b.chart.setCrosshairPosition).toHaveBeenCalledTimes(1);
    expect(b.chart.setCrosshairPosition).toHaveBeenCalledWith(-1, '2026-08-02', b.series);
    expect(a.chart.setCrosshairPosition).not.toHaveBeenCalled();
  });

  it('follows the other way, and clears the other when the pointer leaves', () => {
    const { a, b } = pair();
    b.move('2026-08-01', 0);
    expect(a.chart.setCrosshairPosition).toHaveBeenCalledWith(1, '2026-08-01', a.series);
    b.move();
    expect(a.chart.clearCrosshairPosition).toHaveBeenCalledTimes(1);
    expect(b.chart.clearCrosshairPosition).not.toHaveBeenCalled();
  });

  it('clears a chart that has no bar there or no series yet', () => {
    const sync = new TimeScaleSync();
    const [a, b, c] = [fakeCrosshair({ 1: 2 }), fakeCrosshair({}), fakeCrosshair({ 1: 1 })];
    sync.registerCrosshair(a.api, () => a.series);
    sync.registerCrosshair(b.api, () => b.series);
    sync.registerCrosshair(c.api, () => null);
    a.move('2026-08-02', 1);
    for (const other of [b, c]) {
      expect(other.chart.setCrosshairPosition).not.toHaveBeenCalled();
      expect(other.chart.clearCrosshairPosition).toHaveBeenCalledTimes(1);
    }
  });

  it('stops once released, and a second release is harmless', () => {
    const { a, b, release } = pair();
    release();
    release();
    expect(a.listeners()).toBe(0);
    b.move('2026-08-02', 1);
    expect(a.chart.setCrosshairPosition).not.toHaveBeenCalled();
  });
});
```

Append inside `describe('sb-time-series linked scrolling (v246 §A3)')` of `time-series.spec.ts`:

```ts
  it('links its crosshair with the same sync and releases both together (v255 §2.1)', () => {
    const { sync } = spiedSync();
    const leave = vi.fn();
    const register = vi.spyOn(sync, 'registerCrosshair').mockReturnValue(leave);
    const fixture = mountSynced(sync);
    expect(register).toHaveBeenCalledTimes(1);
    expect(register.mock.calls[0][0]).toBe(inside(fixture).chart);
    set(fixture, 'kind', 'baseline');
    expect(register.mock.calls[0][1]()).toBe(inside(fixture).series);
    set(fixture, 'sync', null);
    expect(leave).toHaveBeenCalledTimes(1);
  });
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/time-scale-sync.spec.ts --include src/app/ui/chart/time-series.spec.ts`
Expected: FAIL — no `registerCrosshair`.

- [ ] **Step 2: Implement the synced hover**

In `frontend/src/app/ui/chart/time-scale-sync.ts`, the type import becomes

```ts
import type {
  IChartApi, ISeriesApi, LogicalRange, LogicalRangeChangeEventHandler, MouseEventParams, SeriesType, Time,
} from 'lightweight-charts';
```

and the class gains, below `following`:

```ts
  private readonly crosshairs = new Map<IChartApi, () => ISeriesApi<SeriesType> | null>();
  private pointedAt: Time | null = null;
  private pointing = false;
```

and below `register`:

```ts
  /** v255 §2.1: hovering one chart points the others at the same bar. `series`
   *  is read per move, because a kind change replaces it. The returned
   *  function leaves the group (safe to call twice). */
  registerCrosshair(chart: IChartApi, series: () => ISeriesApi<SeriesType> | null): () => void {
    const handler = (param: MouseEventParams) => this.point(chart, param);
    this.crosshairs.set(chart, series);
    chart.subscribeCrosshairMove(handler);
    return () => {
      this.crosshairs.delete(chart);
      chart.unsubscribeCrosshairMove(handler);
    };
  }

  /** A follower reports the move it was given: `pointing` drops an echo that
   *  comes at once, `pointedAt` one that comes after the call stack unwound. */
  private point(source: IChartApi, param: MouseEventParams): void {
    const time = param.time ?? null;
    if (this.pointing || time === this.pointedAt) return;
    this.pointedAt = time;
    this.pointing = true;
    try {
      for (const [chart, series] of this.crosshairs) {
        if (chart !== source) this.pointOne(chart, series(), time, param.logical);
      }
    } finally {
      this.pointing = false;
    }
  }

  private pointOne(chart: IChartApi, series: ISeriesApi<SeriesType> | null, time: Time | null, at?: number): void {
    const bar = series && at !== undefined ? series.dataByIndex(at) : null;
    if (!series || !bar || time === null) return chart.clearCrosshairPosition();
    const price = 'value' in bar ? bar.value : 'close' in bar ? bar.close : 0;
    chart.setCrosshairPosition(price as number, time, series);
  }
```

`lightweight-charts` hands business-day strings through unchanged (`collapseByDay` keys are strings), so `===` compares days.

In `frontend/src/app/ui/chart/time-series.ts`, `link`'s last statement and closing brace become the following (the original brace now closes `join`)

```ts
    this.releaseSync = sync ? this.join(sync, this.chart) : null;
  }

  private join(sync: TimeScaleSync, chart: IChartApi): () => void {
    const leaveRange = sync.register(chart);
    const leaveCrosshair = sync.registerCrosshair(chart, () => this.series);
    return () => { leaveRange(); leaveCrosshair(); };
```

Run the Step 1 command. Expected: PASS.

- [ ] **Step 3: Run the task's specs**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/time-scale-sync.spec.ts --include src/app/ui/chart/time-series.spec.ts --include src/app/workspaces/analytics/tabs/overview.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/app/ui/chart/time-scale-sync.ts frontend/src/app/ui/chart/time-scale-sync.spec.ts   frontend/src/app/ui/chart/time-series.ts frontend/src/app/ui/chart/time-series.spec.ts
git commit -m "feat(ui): charts in one TimeScaleSync share their crosshair (V257-1c)"
```

### Task V257-1d: The equity pair in fullscreen, behind a fullscreen-only toolbar

**Model:** sonnet — binding two finished components into one tab; the lifecycle traps are decided below.

**Files:**
- Modify: `frontend/src/app/workspaces/analytics/tabs/equity-header.ts`
- Modify: `frontend/src/app/workspaces/analytics/tabs/equity-header.spec.ts`
- Modify: `frontend/src/app/workspaces/analytics/tabs/overview.ts`
- Modify (created by V252): `frontend/src/app/workspaces/analytics/tabs/overview.component.scss`
- Modify: `frontend/src/app/workspaces/analytics/tabs/overview.spec.ts`

**Interfaces:**
- Consumes: V255-11 `ChartToolbar` (`chartKey`, `layers`, `ranges` default empty; output `fullscreen`); V255-12 `ChartFullscreen` (`[(open)]`, `label`, `<ng-template>` content stamped only while open in a `auto / minmax(0, 1fr)` grid); V257-1b `.equity-bar`, `header()`, `equityLabel()`.
- Produces (V257-5 audits it): `fullscreenPairHeights(viewportHeight: number): {equity: number; drawdown: number}`; `OverviewTab` protected `fullscreen = signal(false)`; DOM: the only `sb-chart-toolbar` on the closed overview is `.equity-bar sb-chart-toolbar`, the fullscreen is `.equity-panel sb-chart-fullscreen` holding a toolbar and `.fs-pair` with two `sb-time-series`.

Rules (spec §4; Handoff 5, 10): the pair in fullscreen is a second pair on the same computed points with its own `TimeScaleSync`, so nothing refetches and the page pair keeps its instances, pan and zoom. Its labels equal the page's (no second reveal, part decision). The fullscreen element sits **outside** the panel's state branches: a refetch error while it is open must not destroy it, because `ChartFullscreen` never steps back over its history entry when destroyed. Its body shows the empty text when the points vanish. Heights come from the viewport; on a short landscape phone the pair scrolls inside the sheet.

- [ ] **Step 1: Write the failing fullscreen tests**

Append to `frontend/src/app/workspaces/analytics/tabs/equity-header.spec.ts` (import `fullscreenPairHeights`):

```ts
describe('fullscreenPairHeights (v255 §4)', () => {
  it('splits what the sheet leaves, equity above drawdown', () => {
    expect(fullscreenPairHeights(1020)).toEqual({ equity: 520, drawdown: 280 });
  });

  it('keeps both readable on a short landscape phone, where the pair scrolls', () => {
    expect(fullscreenPairHeights(360)).toEqual({ equity: 160, drawdown: 100 });
    expect(fullscreenPairHeights(0)).toEqual({ equity: 160, drawdown: 100 });
  });
});
```

In `overview.spec.ts`, import `ChartToolbar` from `'../../../ui/chart/chart-toolbar'` and `installDialogPolyfill` from `'../../../testing/dialog-polyfill'`, call `installDialogPolyfill();` below `installMatchMediaPolyfill();`, add `afterEach` to the `vitest` import, and append:

```ts
describe('OverviewTab equity fullscreen (v255 §4, Handoff 5)', () => {
  let back: ReturnType<typeof vi.spyOn>;
  beforeEach(() => {
    TestBed.resetTestingModule();
    back = vi.spyOn(window.history, 'back').mockImplementation(() => undefined);
  });
  afterEach(() => back.mockRestore());

  const toolbars = (fixture: ComponentFixture<unknown>) =>
    fixture.debugElement.queryAll(By.directive(ChartToolbar)).map((d) => d.componentInstance as ChartToolbar);
  const dialog = (el: HTMLElement) => el.querySelector('.equity-panel sb-chart-fullscreen dialog') as HTMLDialogElement;
  function opened(over: Record<string, unknown> = {}) {
    const { fixture, el } = render(over);
    toolbars(fixture)[0].fullscreen.emit();
    fixture.detectChanges();
    return { fixture, el };
  }

  it('has a toolbar with fullscreen only: no ranges, no layers', () => {
    const { el, fixture } = render();
    const buttons = el.querySelectorAll('.equity-bar sb-chart-toolbar button');
    expect([...buttons].map((b) => b.getAttribute('aria-label'))).toEqual(['Fullscreen']);
    expect(toolbars(fixture)[0].chartKey()).toBeNull();
    expect(timeSeries(fixture)).toHaveLength(2);
  });

  it('opens a second pair with its own sync; the page pair is not rebuilt and nothing refetches', () => {
    const reload = vi.fn();
    const { fixture, el } = render({ reload });
    const page = timeSeries(fixture);
    const canvases = page.map((c) => (c as unknown as { chart: unknown }).chart);
    toolbars(fixture)[0].fullscreen.emit();
    fixture.detectChanges();
    expect(dialog(el).open).toBe(true);
    const all = timeSeries(fixture);
    expect(all).toHaveLength(4);
    expect(all.slice(0, 2)).toEqual(page);
    expect(page.map((c) => (c as unknown as { chart: unknown }).chart)).toEqual(canvases);
    const [, , equity, drawdown] = all;
    expect([equity.kind(), drawdown.kind()]).toEqual(['area', 'baseline']);
    expect(equity.sync()).toBe(drawdown.sync());
    expect(equity.sync()).not.toBe(page[0].sync());
    expect([equity.points(), drawdown.points()]).toEqual([page[0].points(), page[1].points()]);
    expect(reload).not.toHaveBeenCalled();
  });

  it('keeps the page labels, so the copies reuse the spent draw key (Handoff 10)', () => {
    const labels = timeSeries(opened().fixture).map((c) => c.label());
    expect(labels.slice(2)).toEqual(labels.slice(0, 2));
    expect(labels.map((l) => l.split(',')[0])[0]).toBe('Equity curve');
  });

  it('repeats the header in the sheet and follows the window height', () => {
    const { fixture, el } = opened();
    expect(dialog(el).querySelector('.fs-pair .figures')!.textContent).toBe(el.querySelector('.equity-head .figures')!.textContent);
    const height = window.innerHeight;
    try {
      Object.defineProperty(window, 'innerHeight', { value: 1020, configurable: true, writable: true });
      window.dispatchEvent(new Event('resize'));
      fixture.detectChanges();
      expect(timeSeries(fixture).slice(2).map((c) => c.height())).toEqual([520, 280]);
      expect(timeSeries(fixture).slice(0, 2).map((c) => c.height())).toEqual([200, 120]);
    } finally {
      Object.defineProperty(window, 'innerHeight', { value: height, configurable: true, writable: true });
    }
  });

  it('closes from its own ⤢ and from Back, leaving the page pair', () => {
    const { fixture, el } = opened();
    const page = timeSeries(fixture).slice(0, 2);
    toolbars(fixture)[1].fullscreen.emit();
    fixture.detectChanges();
    expect([dialog(el).open, timeSeries(fixture).length]).toEqual([false, 2]);
    back.mockClear();
    toolbars(fixture)[0].fullscreen.emit();
    fixture.detectChanges();
    window.dispatchEvent(new PopStateEvent('popstate', { state: null }));
    fixture.detectChanges();
    expect(dialog(el).open).toBe(false);
    expect(back).not.toHaveBeenCalled();
    expect(timeSeries(fixture)).toEqual(page);
  });

  it('survives a refetch error while open, and says so when the points vanish', () => {
    const equityCurve = signal<unknown>(storeStub().equityCurve());
    const equityCurveError = signal<string | null>(null);
    const { fixture, el } = opened({ equityCurve, equityCurveError });
    equityCurveError.set('boom');
    fixture.detectChanges();
    expect(dialog(el).open).toBe(true);
    expect(timeSeries(fixture)).toHaveLength(2);
    equityCurve.set({ points: [], points_n: 0, as_of: null, scope: {}, n: 0 });
    fixture.detectChanges();
    expect(dialog(el).textContent).toContain('No closed trades in this scope');
  });

  it('offers no toolbar while loading, failed or empty', () => {
    const states: Record<string, unknown>[] = [
      { equityCurve: signal(null) },
      { equityCurve: signal(null), equityCurveError: signal('boom') },
      { equityCurve: signal({ points: [], points_n: 0, as_of: null, scope: {}, n: 0 }) },
    ];
    for (const state of states) {
      TestBed.resetTestingModule();
      expect(toolbars(render(state).fixture)).toHaveLength(0);
    }
  });

  it('scrolls the pair inside the sheet, never the page', () => {
    const css = componentCss('app/workspaces/analytics/tabs/overview.ts');
    expect(ruleBody(css, '.fs-pair')).toMatch(/min-height: 0;[\s\S]*overflow: hidden auto;/);
  });
});
```

(V252 already imports `componentCss` here; add `ruleBody` from the same module.)

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/tabs/equity-header.spec.ts --include src/app/workspaces/analytics/tabs/overview.spec.ts`
Expected: FAIL — no `fullscreenPairHeights`, no `sb-chart-toolbar` on the overview.

- [ ] **Step 2: Implement the fullscreen pair**

Append to `frontend/src/app/workspaces/analytics/tabs/equity-header.ts`:

```ts
/** What the fullscreen sheet spends on its title, toolbar, header line and the Drawdown title. */
const FULLSCREEN_CHROME = 220;
const EQUITY_SHARE = 0.65;

/** v255 §4: the pair fills the sheet; below the floors it scrolls inside it. */
export function fullscreenPairHeights(viewportHeight: number): { equity: number; drawdown: number } {
  const room = Math.max(0, viewportHeight - FULLSCREEN_CHROME);
  return {
    equity: Math.max(160, Math.round(room * EQUITY_SHARE)),
    drawdown: Math.max(100, room - Math.round(room * EQUITY_SHARE)),
  };
}
```

In `frontend/src/app/workspaces/analytics/tabs/overview.ts`:

1. Imports: `ChartFullscreen` from `'../../../ui/chart/chart-fullscreen'`, `ChartToolbar` from `'../../../ui/chart/chart-toolbar'`, `fullscreenPairHeights` from `'./equity-header'`; add the two components to `imports`, and `host: { '(window:resize)': 'measure()' },` to the decorator.
2. In `.equity-bar`, after the `.equity-head` div:

```html
            <sb-chart-toolbar (fullscreen)="fullscreen.set(true)" />
```

3. Directly before `<p class="benchmark-link-row">`:

```html
        <sb-chart-fullscreen [(open)]="fullscreen" label="Equity and drawdown">
          <ng-template>
            <sb-chart-toolbar (fullscreen)="fullscreen.set(false)" />
            <div class="fs-pair">
              @if (points().length) {
                <div class="equity-head" [class.thin]="header().smallN">
                  <p class="figures num">{{ header().text }}</p>
                  @if (header().weakNote; as note) { <p class="weak-note">{{ note }}</p> }
                </div>
                <sb-time-series kind="area" [points]="equityPoints()" [valueFormat]="equityFormat()"
                  [height]="fsHeights().equity" [label]="equityLabel()" [sync]="fsSync" />
                <div class="pane-head"><h4 class="pane-label">Drawdown</h4></div>
                <sb-time-series kind="baseline" [points]="drawdownPoints()" valueFormat="r"
                  [height]="fsHeights().drawdown" [label]="drawdownLabel" [sync]="fsSync" />
              } @else {
                <sb-empty-state [title]="emptyScopeText" reason="measured-zero" />
              }
            </div>
          </ng-template>
        </sb-chart-fullscreen>
```

4. In the class, below `drawdownLabel`:

```ts
  /** v255 §4: a second pair, so the page pair keeps its pan and zoom. Its
   *  labels are the page's: the draw key is spent and the copies appear at
   *  once (Handoff 10). */
  protected readonly fullscreen = signal(false);
  protected readonly fsSync = new TimeScaleSync();
  private readonly windowHeight = signal(window.innerHeight);
  protected readonly fsHeights = computed(() => fullscreenPairHeights(this.windowHeight()));
  protected measure(): void {
    this.windowHeight.set(window.innerHeight);
  }
```

Add to `overview.component.scss` below `.weak-note`:

```scss
/* v255 §4: the fullscreen pair; short sheets scroll it, never the page. */
.fs-pair { min-width: 0; min-height: 0; overflow: hidden auto; }
```

- [ ] **Step 3: Run the task's specs**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/tabs/equity-header.spec.ts --include src/app/workspaces/analytics/tabs/overview.spec.ts --include src/app/workspaces/analytics/tabs/overview-label-basis.spec.ts --include src/app/workspaces/analytics/analytics.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/spacing.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/app/workspaces/analytics/tabs/equity-header.ts frontend/src/app/workspaces/analytics/tabs/equity-header.spec.ts   frontend/src/app/workspaces/analytics/tabs/overview.ts frontend/src/app/workspaces/analytics/tabs/overview.component.scss   frontend/src/app/workspaces/analytics/tabs/overview.spec.ts
git commit -m "feat(ui): equity and drawdown open fullscreen as a second synced pair (V257-1d)"
```
