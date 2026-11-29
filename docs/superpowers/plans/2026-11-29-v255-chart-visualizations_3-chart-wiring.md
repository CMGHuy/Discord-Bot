# v255 Part 3 — Chart wiring: crosshair strip, card and touch; `TradeChart` R overlay and crosshair surfaces; hosts and the compact chart; per-chart prefs and the toolbar

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v255-chart-visualizations-design.md](../specs/2026-11-26-v255-chart-visualizations-design.md)
**Index:** [2026-11-29-v255-chart-visualizations_0-index.md](2026-11-29-v255-chart-visualizations_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Review Focus`, `## Parallelisation`, the task ledger and the `## Handoff` decisions (17–19 in particular) all live there and bind every task below.

Tasks V255-8, V255-8b, V255-9, V255-9b; V255-10, V255-11 and V255-11b are in [`_3b-hosts-and-toolbar.md`](2026-11-29-v255-chart-visualizations_3b-hosts-and-toolbar.md) (1500-line cap). Run strictly in
id order, one implementer at a time, after Part 2 and 2b (V255-4..V255-7)
are merged on the plan's branch. `FE/` in prose means `frontend/src/app/`.
Every frontend run is the narrow one:

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/<path>.spec.ts
```

No task runs the whole frontend suite or the full Python suite; CI does.

Symbols consumed from earlier parts (exact, as committed):

- V255-5 `ui/chart/r-basis.ts`: `RBasis`, `rBasis(row)`, `rAt(price, b)`, `rLabel(r, {fixed?})`, `levelsWithBasis(levels, row)`, `planStripText(levels, b)`; `PlanLines.render(levels, palette, from, to, basis = null, rOnPlot = true)`.
- V255-6 `ui/chart/fill-markers.ts`: `FillMarker {kind, time, price, text, tone, above}`, `fillMarkers(row, basis, bars, partialAt)`, `barTimeFor(iso, bars)`, `stackLabels(ys, gapPx)`; `MarkerSpec.text?`, `textVisible?`, `labelOffsetPx?`.
- V255-7 `ui/chart/excursion-boxes.ts`: `ExcursionBox {kind, spec, label, estimate}`, `excursionBoxes(row, journal, palette, bars = [])` (Handoff 17), `excursionPrices(boxes)`; `ui/chart/r-ruler.ts`: `RulerGeometry`, `rulerGeometry(b, levels, dotR)`, `RRuler` (`sb-r-ruler`, input `geometry`); `BoxSpec.dash?`.
- v254 V254-2: `ViewportService.finePointer`, `viewportStub(viewport, { finePointer })` (`ui/testing/viewport-stub.ts`); V254-16 `TradeDrawer` as split-detail content. V252: `componentCss(tsSrcRelPath, selector?)` (`ui/testing/component-css.ts`), `@use 'sb' as *;` with the `phone`, `coarse-pointer` mixins.

# Phase 4 — Chart wiring

### Task V255-8: Crosshair fields, info strip, desktop card

**Model:** sonnet — one pure module and two presentational components with fixed rules (spec §1.4, D5); nothing wires into the chart yet.

**Files:**
- Create: `frontend/src/app/ui/chart/crosshair-info.ts`
- Create: `frontend/src/app/ui/chart/crosshair-info.spec.ts`
- Create: `frontend/src/app/ui/chart/chart-info.ts`
- Create: `frontend/src/app/ui/chart/chart-info.info-strip.component.scss`
- Create: `frontend/src/app/ui/chart/chart-info.card.component.scss`
- Create: `frontend/src/app/ui/chart/chart-info.spec.ts`

**Interfaces:**
- Consumes: V255-5 `RBasis`, `rBasis`, `rAt`, `rLabel`; `ChartBar {t (epoch s), o, h, l, c, v}`, `ChartLevels`, `TradeRow` (`opened_at`, `closed_at`, `direction`).
- Produces (V255-9 consumes, exact): `CrosshairFields {date; holdDay; holdTotal; open; high; low; close; rFromEntry; toTargetPct}`; `crosshairFields(bar, row, b, levels): CrosshairFields`; `crosshairLines(f): string[]`; `cardSide(x, width, cardW): 'left' | 'right'`; `barDate(t: number): string` (`Wed 11 Nov 2026`, UTC); `CARD_GAP_PX = 16`; `ChartInfoStrip` (`sb-chart-info-strip`, inputs `fields: CrosshairFields | null`, `planStrip: string | null`); `ChartCard` (`sb-chart-card`, inputs `fields` (required), `x`, `y`, `side`); `CARD_WIDTH_PX = 200`. The touch gesture is V255-8b.

Rules (spec §1.4): the hold day counts Mon–Fri days from the open date to the bar's date, both ends included (the browser has no exchange calendar, so a holiday counts); the card says `day 8 of hold` for an open trade, `day 8 of 12` for a closed one. Bars before the open date or after the close date have no hold day. R from entry is `rAt(close)`. Distance to target is to the nearest target still ahead of the close in the trade's direction, as an unsigned percent of the close. The card is a desktop overlay (`aria-hidden`, pointer-events none); the strip is the touch and compact surface and holds a polite live region.

- [ ] **Step 1: Write the failing field tests**

Create `frontend/src/app/ui/chart/crosshair-info.spec.ts`:

```ts
import { describe, expect, it } from 'vitest';

import { ChartBar, ChartLevels, TradeRow } from '../../api/models';
import { CARD_GAP_PX, cardSide, crosshairFields, crosshairLines } from './crosshair-info';
import { rBasis } from './r-basis';

const T = (y: number, m: number, d: number) => Date.UTC(y, m - 1, d) / 1000;
const bar = (t: number, c = 104.8) => ({ t, o: 103, h: 105.5, l: 102.25, c, v: 1 }) as ChartBar;
const row = (o: Partial<TradeRow> = {}) => ({ id: 'p1', status: 'CLOSED', ticker: 'AAPL', direction: 'bullish',
  entry: 100, stop_loss: 100, risk_stop: 96, opened_at: '2026-11-02T15:00:00Z',
  closed_at: '2026-11-17T20:00:00Z', ...o }) as TradeRow;
const LEVELS = { entry: 100, stop: 96, target1: 110, target2: 120, working_stop: null } as ChartLevels;

describe('crosshairFields (v255 §1.4)', () => {
  it('reads date, hold day of total, OHLC, R from the original stop and distance to the next target', () => {
    const f = crosshairFields(bar(T(2026, 11, 11)), row(), rBasis(row()), LEVELS);
    expect(f.date).toBe('Wed 11 Nov 2026');
    expect([f.holdDay, f.holdTotal]).toEqual([8, 12]);
    expect(f.rFromEntry).toBeCloseTo(1.2, 6);
    expect(f.toTargetPct).toBeCloseTo(4.962, 3);
    expect(crosshairLines(f)).toEqual([
      'Wed 11 Nov 2026 · day 8 of 12',
      'O 103.00 H 105.50 L 102.25 C 104.80',
      '+1.2R from entry · 5.0% to target',
    ]);
  });

  it('says "of hold" while the trade is open', () => {
    const open = row({ status: 'ACTIVE', closed_at: null });
    expect(crosshairLines(crosshairFields(bar(T(2026, 11, 11)), open, rBasis(open), LEVELS))[0])
      .toBe('Wed 11 Nov 2026 · day 8 of hold');
  });

  it('has no hold day before the fill or after the exit', () => {
    const before = crosshairFields(bar(T(2026, 10, 30)), row(), rBasis(row()), LEVELS);
    const after = crosshairFields(bar(T(2026, 11, 18)), row(), rBasis(row()), LEVELS);
    expect([before.holdDay, before.holdTotal, after.holdDay]).toEqual([null, null, null]);
    expect(crosshairLines(before)[0]).toBe('Fri 30 Oct 2026');
  });

  it('measures to the nearest target still ahead, for a long and a short', () => {
    expect(crosshairFields(bar(T(2026, 11, 11), 112), row(), rBasis(row()), LEVELS).toTargetPct).toBeCloseTo(7.1429, 3);
    const short = row({ direction: 'bearish', risk_stop: 104, stop_loss: 104 });
    const levels = { ...LEVELS, stop: 104, target1: 90, target2: 80 };
    const f = crosshairFields(bar(T(2026, 11, 11), 95), short, rBasis(short), levels);
    expect(f.toTargetPct).toBeCloseTo(5.2632, 3);
    expect(f.rFromEntry).toBeCloseTo(1.25, 6);
  });

  it('prints no R without a basis and no distance with no target ahead', () => {
    const f = crosshairFields(bar(T(2026, 11, 11), 125), null, null, LEVELS);
    expect([f.rFromEntry, f.toTargetPct, f.holdDay]).toEqual([null, null, null]);
    expect(crosshairLines(f)).toHaveLength(2);
  });
});

describe('cardSide', () => {
  it('flips the card left when it would cross the right edge', () => {
    expect(cardSide(700, 800, 160)).toBe('left');
    expect(cardSide(800 - CARD_GAP_PX - 160, 800, 160)).toBe('right');
    expect(cardSide(100, 800, 160)).toBe('right');
  });
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/crosshair-info.spec.ts`
Expected: FAIL — cannot resolve `./crosshair-info`.

- [ ] **Step 2: Implement the fields**

Create `frontend/src/app/ui/chart/crosshair-info.ts`:

```ts
import { ChartBar, ChartLevels, TradeRow } from '../../api/models';
import { RBasis, rAt, rLabel } from './r-basis';

/**
 * v255 §1.4 -- what the crosshair reads at one bar. One source for the
 * desktop card and the touch info strip, so both say the same thing. R is
 * from the original stop (D1); the hold day counts Mon–Fri calendar days
 * (no exchange calendar here, so a holiday counts).
 */
export interface CrosshairFields {
  date: string;
  holdDay: number | null;
  holdTotal: number | null;
  open: number;
  high: number;
  low: number;
  close: number;
  rFromEntry: number | null;
  toTargetPct: number | null;
}

/** Space between the crosshair and the card, in CSS px. */
export const CARD_GAP_PX = 16;

const DAY_MS = 86_400_000;
const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

const finite = (x: number | null | undefined): x is number => typeof x === 'number' && Number.isFinite(x);
const utcDay = (ms: number) => Math.floor(ms / DAY_MS) * DAY_MS;

/** Mon–Fri days from `fromMs` to `toMs`, both ends counted; null when `to` is earlier. */
function weekdays(fromMs: number, toMs: number): number | null {
  const a = utcDay(fromMs);
  const b = utcDay(toMs);
  if (b < a) return null;
  let n = 0;
  for (let d = a; d <= b; d += DAY_MS) {
    const w = new Date(d).getUTCDay();
    if (w !== 0 && w !== 6) n += 1;
  }
  return n;
}

export function barDate(t: number): string {
  const d = new Date(t * 1000);
  return `${WEEKDAYS[d.getUTCDay()]} ${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`;
}

function hold(barMs: number, row: TradeRow | null): { day: number | null; total: number | null } {
  const opened = row?.opened_at ? Date.parse(row.opened_at) : NaN;
  if (!Number.isFinite(opened)) return { day: null, total: null };
  const closed = row?.closed_at ? Date.parse(row.closed_at) : NaN;
  const hasClose = Number.isFinite(closed);
  if (hasClose && utcDay(barMs) > utcDay(closed)) return { day: null, total: null };
  const day = weekdays(opened, barMs);
  return { day, total: day !== null && hasClose ? weekdays(opened, closed) : null };
}

function nextTarget(close: number, dir: 1 | -1, levels: ChartLevels | null): number | null {
  const ahead = [levels?.target1, levels?.target2].filter(finite).filter((p) => (p - close) * dir > 0);
  if (!ahead.length) return null;
  return dir === 1 ? Math.min(...ahead) : Math.max(...ahead);
}

export function crosshairFields(
  bar: ChartBar, row: TradeRow | null, b: RBasis | null, levels: ChartLevels | null,
): CrosshairFields {
  const { day, total } = hold(bar.t * 1000, row);
  const dir = b?.dir ?? (row?.direction === 'bearish' ? -1 : 1);
  const target = nextTarget(bar.c, dir, levels);
  return {
    date: barDate(bar.t),
    holdDay: day,
    holdTotal: total,
    open: bar.o,
    high: bar.h,
    low: bar.l,
    close: bar.c,
    rFromEntry: b ? rAt(bar.c, b) : null,
    toTargetPct: target === null || bar.c === 0 ? null : (Math.abs(target - bar.c) / bar.c) * 100,
  };
}

function holdText(f: CrosshairFields): string | null {
  if (f.holdDay === null) return null;
  return f.holdTotal === null ? `day ${f.holdDay} of hold` : `day ${f.holdDay} of ${f.holdTotal}`;
}

export function crosshairLines(f: CrosshairFields): string[] {
  const p = (x: number) => x.toFixed(2);
  const hd = holdText(f);
  const reading = [
    f.rFromEntry === null ? null : `${rLabel(f.rFromEntry, { fixed: true })} from entry`,
    f.toTargetPct === null ? null : `${f.toTargetPct.toFixed(1)}% to target`,
  ].filter((s): s is string => s !== null);
  return [
    hd ? `${f.date} · ${hd}` : f.date,
    `O ${p(f.open)} H ${p(f.high)} L ${p(f.low)} C ${p(f.close)}`,
    ...(reading.length ? [reading.join(' · ')] : []),
  ];
}

/** The card sits right of the crosshair unless it would cross the edge. */
export function cardSide(x: number, width: number, cardW: number): 'left' | 'right' {
  return x + CARD_GAP_PX + cardW > width ? 'left' : 'right';
}
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/crosshair-info.spec.ts`
Expected: PASS.

- [ ] **Step 3: Write the failing strip and card tests**

Create `frontend/src/app/ui/chart/chart-info.spec.ts`:

```ts
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { componentCss } from '../testing/component-css';
import { ChartCard, ChartInfoStrip } from './chart-info';
import { CrosshairFields } from './crosshair-info';

const F: CrosshairFields = { date: 'Wed 11 Nov 2026', holdDay: 8, holdTotal: 12, open: 103, high: 105.5,
  low: 102.25, close: 104.8, rFromEntry: 1.2, toTargetPct: 4.96 };

beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

describe('sb-chart-info-strip (v255 §1.4, D5)', () => {
  it('shows the plan line and the crosshair reading in a live region', () => {
    const fixture = TestBed.createComponent(ChartInfoStrip);
    fixture.componentRef.setInput('planStrip', 'E 100.00 0R · SL 96.00 −1R');
    fixture.componentRef.setInput('fields', F);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('.plan')?.textContent?.trim()).toBe('E 100.00 0R · SL 96.00 −1R');
    const reading = el.querySelector('.reading')!;
    expect(reading.getAttribute('aria-live')).toBe('polite');
    expect(reading.textContent).toContain('day 8 of 12');
    expect(reading.textContent).toContain('+1.2R from entry');
  });

  it('keeps the live region empty with no crosshair, and drops the plan line without a plan', () => {
    const fixture = TestBed.createComponent(ChartInfoStrip);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('.plan')).toBeNull();
    expect(el.querySelector('.reading')?.textContent?.trim()).toBe('');
  });

  it('wraps instead of scrolling sideways', () => {
    expect(componentCss('app/ui/chart/chart-info.ts', 'sb-chart-info-strip')).toMatch(/overflow-wrap:\s*anywhere/);
  });
});

describe('sb-chart-card (v255 §1.4)', () => {
  function card(side: 'left' | 'right') {
    const fixture = TestBed.createComponent(ChartCard);
    fixture.componentRef.setInput('fields', F);
    fixture.componentRef.setInput('x', 120);
    fixture.componentRef.setInput('y', 40);
    fixture.componentRef.setInput('side', side);
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('prints every crosshair line at the crosshair, hidden from assistive tech', () => {
    const el = card('right');
    expect([...el.querySelectorAll('.line')].map((l) => l.textContent?.trim())).toEqual([
      'Wed 11 Nov 2026 · day 8 of 12', 'O 103.00 H 105.50 L 102.25 C 104.80', '+1.2R from entry · 5.0% to target',
    ]);
    expect(el.getAttribute('aria-hidden')).toBe('true');
    expect(el.style.left).toBe('120px');
    expect(el.style.top).toBe('40px');
    expect(el.classList).not.toContain('left');
  });

  it('flips to the left side', () => {
    expect(card('left').classList).toContain('left');
  });

  it('never takes the pointer from the chart', () => {
    expect(componentCss('app/ui/chart/chart-info.ts', 'sb-chart-card')).toMatch(/pointer-events:\s*none/);
  });
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/chart-info.spec.ts`
Expected: FAIL — cannot resolve `./chart-info`.

- [ ] **Step 4: Implement the strip and the card**

Create `frontend/src/app/ui/chart/chart-info.ts`:

```ts
import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { CrosshairFields, crosshairLines } from './crosshair-info';

/** The card's width in CSS px; `TradeChart` passes it to `cardSide`. */
export const CARD_WIDTH_PX = 200;

/**
 * v255 §1.4 / D5 -- the touch and compact surface: a fixed strip above the
 * price pane, never over the plot. Line one is the plan with R (on a phone
 * also the marker and box text the plot leaves out); line two the crosshair
 * reading. The live region is always present so a reading is announced.
 */
@Component({
  selector: 'sb-chart-info-strip',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './chart-info.info-strip.component.scss',
  template: `
    @if (planStrip(); as plan) { <p class="plan">{{ plan }}</p> }
    <p class="reading" aria-live="polite">{{ reading() }}</p>
  `,
})
export class ChartInfoStrip {
  readonly fields = input<CrosshairFields | null>(null);
  readonly planStrip = input<string | null>(null);

  protected readonly reading = computed(() => {
    const f = this.fields();
    return f ? crosshairLines(f).join(' · ') : '';
  });
}

/** v255 §1.4 -- the desktop card: follows the crosshair, flips at the edge. */
@Component({
  selector: 'sb-chart-card',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './chart-info.card.component.scss',
  host: {
    'aria-hidden': 'true',
    '[class.left]': "side() === 'left'",
    '[style.left.px]': 'x()',
    '[style.top.px]': 'y()',
  },
  template: `@for (line of lines(); track $index) { <span class="line">{{ line }}</span> }`,
})
export class ChartCard {
  readonly fields = input.required<CrosshairFields>();
  readonly x = input(0);
  readonly y = input(0);
  readonly side = input<'left' | 'right'>('right');

  protected readonly lines = computed(() => crosshairLines(this.fields()));
}
```

Create `frontend/src/app/ui/chart/chart-info.info-strip.component.scss`:

```scss
@use 'sb' as *;

:host {
  display: block;
  padding: var(--space-4) var(--space-8);
  font-size: var(--text-micro);
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}

p { margin: 0; overflow-wrap: anywhere; }

.reading { color: var(--text); }
```

Create `frontend/src/app/ui/chart/chart-info.card.component.scss`:

```scss
@use 'sb' as *;

:host {
  position: absolute;
  z-index: 2;
  display: grid;
  gap: var(--space-2);
  width: 200px;
  padding: var(--space-6) var(--space-8);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--surface-raised);
  color: var(--text);
  font-size: var(--text-micro);
  font-variant-numeric: tabular-nums;
  pointer-events: none;
  transform: translate(16px, -50%);
}

:host(.left) { transform: translate(calc(-100% - 16px), -50%); }

.line { white-space: nowrap; }
```

- [ ] **Step 5: Run the task's specs**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/crosshair-info.spec.ts --include src/app/ui/chart/chart-info.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/chart/crosshair-info.ts frontend/src/app/ui/chart/crosshair-info.spec.ts
git commit -m "feat(ui): crosshair fields -- hold day, OHLC, R from entry, distance to target (V255-8)"
git add frontend/src/app/ui/chart/chart-info.ts frontend/src/app/ui/chart/chart-info.info-strip.component.scss \
  frontend/src/app/ui/chart/chart-info.card.component.scss frontend/src/app/ui/chart/chart-info.spec.ts
git commit -m "feat(ui): chart info strip and desktop crosshair card (V255-8)"
```

### Task V255-8b: Touch long-press crosshair

**Model:** sonnet — one framework-free pointer state machine with fake-timer tests; no chart, no Angular.

**Files:**
- Create: `frontend/src/app/ui/chart/touch-crosshair.ts`
- Create: `frontend/src/app/ui/chart/touch-crosshair.spec.ts`

**Interfaces:**
- Consumes: nothing from earlier tasks (DOM pointer events only).
- Produces (V255-9b consumes, exact): `LONG_PRESS_MS = 450`, `MOVE_TOLERANCE_PX = 8`; `interface CrosshairTarget {show(x: number): void; move(x: number): void; clear(): void}` (`x` in CSS px from the element's left edge); `class TouchCrosshair {constructor(el: HTMLElement, target: CrosshairTarget); destroy(): void}`.

Rules (spec §1.4): a long-press (450 ms without moving more than 8 px) shows the crosshair; dragging moves it; releasing pins it until the next tap anywhere (a tap on the plot clears it and may start a new press); a finger that moves before the timer fires is a scroll, so the press is dropped and the page scrolls. The mouse is ignored (`pointerType === 'mouse'`) and keeps the chart's own crosshair. `pointercancel` (the browser taking over a scroll) ends a press like `pointerup`.

- [ ] **Step 1: Write the failing test**

Create `frontend/src/app/ui/chart/touch-crosshair.spec.ts`:

```ts
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { LONG_PRESS_MS, TouchCrosshair } from './touch-crosshair';

/** jsdom has no PointerEvent: a MouseEvent of the pointer type carries
 *  clientX/Y, and `pointerType` is only set when a test needs 'mouse'. */
function fire(el: EventTarget, type: string, x = 0, y = 0, pointerType?: string): void {
  const ev = new MouseEvent(type, { clientX: x, clientY: y, bubbles: true, cancelable: true });
  if (pointerType) Object.defineProperty(ev, 'pointerType', { value: pointerType });
  el.dispatchEvent(ev);
}

describe('TouchCrosshair (v255 §1.4)', () => {
  let el: HTMLElement;
  let target: { show: ReturnType<typeof vi.fn>; move: ReturnType<typeof vi.fn>; clear: ReturnType<typeof vi.fn> };
  let touch: TouchCrosshair;

  beforeEach(() => {
    vi.useFakeTimers();
    el = document.createElement('div');
    document.body.appendChild(el);
    target = { show: vi.fn(), move: vi.fn(), clear: vi.fn() };
    touch = new TouchCrosshair(el, target);
  });

  afterEach(() => {
    touch.destroy();
    el.remove();
    vi.useRealTimers();
  });

  it('shows the crosshair after a long press, not before', () => {
    fire(el, 'pointerdown', 60, 30);
    vi.advanceTimersByTime(LONG_PRESS_MS - 1);
    expect(target.show).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(target.show).toHaveBeenCalledWith(60);
  });

  it('moves with the finger, stays on release, and a tap elsewhere clears it', () => {
    fire(el, 'pointerdown', 60, 30);
    vi.advanceTimersByTime(LONG_PRESS_MS);
    fire(el, 'pointermove', 90, 31);
    expect(target.move).toHaveBeenCalledWith(90);
    fire(el, 'pointerup', 90, 31);
    expect(target.clear).not.toHaveBeenCalled();
    fire(document.body, 'pointerdown', 5, 5);
    expect(target.clear).toHaveBeenCalledTimes(1);
  });

  it('lets a vertical swipe scroll the page: moving before the timer cancels the press', () => {
    fire(el, 'pointerdown', 60, 30);
    fire(el, 'pointermove', 61, 60);
    vi.advanceTimersByTime(LONG_PRESS_MS * 2);
    expect(target.show).not.toHaveBeenCalled();
    expect(target.move).not.toHaveBeenCalled();
  });

  it('leaves the mouse to the chart and stops listening once destroyed', () => {
    fire(el, 'pointerdown', 60, 30, 'mouse');
    vi.advanceTimersByTime(LONG_PRESS_MS);
    expect(target.show).not.toHaveBeenCalled();
    touch.destroy();
    fire(el, 'pointerdown', 60, 30);
    vi.advanceTimersByTime(LONG_PRESS_MS);
    expect(target.show).not.toHaveBeenCalled();
  });
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/touch-crosshair.spec.ts`
Expected: FAIL — cannot resolve `./touch-crosshair`.

- [ ] **Step 2: Confirm the failure is the missing module, not the harness**

The only expected error is the unresolved import; a `PointerEvent is not defined` error means a test constructed a `PointerEvent` instead of using `fire()` (jsdom has none). Fix the test, not the implementation.

- [ ] **Step 3: Implement the touch gesture**

Create `frontend/src/app/ui/chart/touch-crosshair.ts`:

```ts
/**
 * v255 §1.4 -- the touch crosshair. Long-press shows it, drag moves it,
 * release pins it until the next tap anywhere. A finger that moves before
 * the timer is a scroll, so the press is dropped and the page scrolls. The
 * mouse is left to the chart's own crosshair.
 */
export const LONG_PRESS_MS = 450;
export const MOVE_TOLERANCE_PX = 8;

export interface CrosshairTarget {
  show(x: number): void;
  move(x: number): void;
  clear(): void;
}

type State = 'idle' | 'pressing' | 'active' | 'pinned';

export class TouchCrosshair {
  private state: State = 'idle';
  private timer: ReturnType<typeof setTimeout> | null = null;
  private startX = 0;
  private startY = 0;
  private readonly onDown = (e: Event) => this.down(e as PointerEvent);
  private readonly onMove = (e: Event) => this.moveTo(e as PointerEvent);
  private readonly onUp = () => this.up();
  private readonly onOutside = (e: Event) => {
    if (this.state === 'pinned' && !this.el.contains(e.target as Node)) this.reset();
  };

  constructor(private readonly el: HTMLElement, private readonly target: CrosshairTarget) {
    el.addEventListener('pointerdown', this.onDown);
    el.addEventListener('pointermove', this.onMove);
    el.addEventListener('pointerup', this.onUp);
    el.addEventListener('pointercancel', this.onUp);
    el.ownerDocument.addEventListener('pointerdown', this.onOutside, true);
  }

  destroy(): void {
    this.cancelTimer();
    this.el.removeEventListener('pointerdown', this.onDown);
    this.el.removeEventListener('pointermove', this.onMove);
    this.el.removeEventListener('pointerup', this.onUp);
    this.el.removeEventListener('pointercancel', this.onUp);
    this.el.ownerDocument.removeEventListener('pointerdown', this.onOutside, true);
  }

  private x(e: PointerEvent): number {
    return e.clientX - this.el.getBoundingClientRect().left;
  }

  private down(e: PointerEvent): void {
    if (e.pointerType === 'mouse') return;
    if (this.state === 'pinned') this.reset();
    this.state = 'pressing';
    this.startX = e.clientX;
    this.startY = e.clientY;
    const x = this.x(e);
    this.timer = setTimeout(() => {
      this.timer = null;
      this.state = 'active';
      this.target.show(x);
    }, LONG_PRESS_MS);
  }

  private moveTo(e: PointerEvent): void {
    if (this.state === 'pressing') {
      if (Math.hypot(e.clientX - this.startX, e.clientY - this.startY) > MOVE_TOLERANCE_PX) {
        this.cancelTimer();
        this.state = 'idle';
      }
      return;
    }
    if (this.state !== 'active') return;
    e.preventDefault();
    this.target.move(this.x(e));
  }

  private up(): void {
    if (this.state === 'active') {
      this.state = 'pinned';
      return;
    }
    this.cancelTimer();
    if (this.state === 'pressing') this.state = 'idle';
  }

  private reset(): void {
    this.cancelTimer();
    this.state = 'idle';
    this.target.clear();
  }

  private cancelTimer(): void {
    if (this.timer !== null) clearTimeout(this.timer);
    this.timer = null;
  }
}
```

- [ ] **Step 4: Run the spec**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/touch-crosshair.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/chart/touch-crosshair.ts frontend/src/app/ui/chart/touch-crosshair.spec.ts
git commit -m "feat(ui): touch long-press crosshair -- a swipe still scrolls, release pins (V255-8b)"
```

### Task V255-9: `TradeChart` R overlay: inputs, basis, plan levels, markers, boxes, ruler, repaint-only effect

**Model:** sonnet — wiring finished pure modules into one component with a fixed contract; the two traps (never recreate the chart, never `fitContent` on a row tick) are spelled out and pinned by tests.

**Files:**
- Modify: `frontend/src/app/ui/chart/trade-chart.ts`
- Modify: `frontend/src/app/ui/chart/trade-chart.spec.ts`
- Modify: `frontend/src/app/ui/chart/price-pane.ts` (autoscale extra prices)
- Modify: `frontend/src/app/ui/chart/chart-prefs.ts` (export `ChartKey` only)

**Interfaces:**
- Consumes: V255-5 `RBasis`, `rBasis`, `rAt`, `levelsWithBasis`, `PlanLines.render(levels, palette, from, to, basis = null, rOnPlot = true)`; V255-6 `FillMarker`, `fillMarkers`, `stackLabels`, `MarkerSpec.text/textVisible/labelOffsetPx`; V255-7 `ExcursionBox`, `excursionBoxes(row, journal, palette, bars)`, `excursionPrices`, `rulerGeometry` (Handoff 17).
- Produces (V255-9b, V255-10, V255-11, V255-13, V255-14 consume, exact):
  - `TradeChart` inputs `trade = input<TradeRow | null>(null)`, `journal = input<JournalEntry | null>(null)`, `partialAt = input<string | null>(null)`, `compact = input(false)`, `chartKey = input<ChartKey>('trade')`.
  - protected `visible: Signal<Record<ChartLayer, boolean>>` (the layer record the chart obeys: `COMPACT_LAYERS` when compact, else `prefs.visible()`; V255-11 switches the non-compact branch to `visibleFor(chartKey)`), `basis`, `planLevels`, `markers`, `boxes`, `ruler: Signal<RulerGeometry | null>`.
  - public `availableLayers: Signal<ChartLayer[]>` (what the payload can draw, hidden or not, in toolbar order `plan, rsi, macd, keltner, volumeProfile`; `[]` when compact).
  - private `paintTrade(visible)`, `renderMarks()`, `clearMarks()`; the repaint-only effect.
  - `export function markSpecs(markers: readonly FillMarker[], boxes: readonly ExcursionBox[], toY: (price: number) => number | null, textVisible: boolean, palette: ChartPalette): MarkerSpec[]`.
  - `price-pane.ts`: `export function pricePaneReferences(levels: ChartLevels | null, extra: readonly number[]): number[]`; `createPricePane(chart, palette, levels, paneIndex = 0, extra: () => readonly number[] = () => [])`.
  - `chart-prefs.ts`: `export type ChartKey = 'trade' | 'ticker' | 'gallery' | 'compact' | 'fullscreen'`.

Wiring rules: the stop line and risk band sit at the original stop via `levelsWithBasis(data.levels, trade)` (Review Focus 1). `TradeDetailStore.trade()` is rewritten by every live quote, so the R overlay (plan lines, fill markers, MFE/MAE boxes) repaints in its own effect that never calls `setData` or `fitContent` and never recreates the chart (Review Focus 3). Compact (§1.6): no MACD/RSI panes, no Keltner/VP overlays; plan and boxes stay. Ruler dot (Handoff 15): `rAt(runner_exit_price ?? exit_price)` when CLOSED, else `rAt(current_price)`. This task draws R on the plot at every width; V255-9b adds `rOnPlot` (phone, D5), the strip, card and touch.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/ui/chart/trade-chart.spec.ts`, add to the imports `import { JournalEntry, TradeRow } from '../../api/models';`, `import { Viewport, ViewportService } from '../breakpoints';`, `import { viewportStub } from '../testing/viewport-stub';`, add `CHART_PREFS_STORE` to the `./chart-prefs` import, `pricePaneReferences` to the `./price-pane` import, `markSpecs` to the `./trade-chart` import, and append:

```ts
describe('TradeChart speaks R (v255 §1)', () => {
  const day = (i: number) => Date.UTC(2026, 10, 2 + i) / 1000;
  const BARS = Array.from({ length: 16 }, (_, i) => ({ t: day(i), o: 100, h: 101 + i * 0.5, l: 99, c: 100 + i * 0.4, v: 10 }));
  const DATA = { ...(PAYLOAD as object), ohlcv: BARS, indicators: { rsi: BARS.map(() => 50) },
    levels: { entry: 100, stop: 100, target1: 108, target2: 112, working_stop: 100 } } as never;
  const ROW = { id: 'p1', origin: 'plan', status: 'CLOSED', ticker: 'AAPL', direction: 'bullish', entry: 100,
    stop_loss: 100, risk_stop: 96, target: 108, target2: 112, exit_price: 106, runner_exit_price: null,
    current_price: null, opened_at: '2026-11-03T15:00:00Z', closed_at: '2026-11-12T15:00:00Z',
    banked_exit_price: null, banked_r: null, banked_fraction: null, r_multiple: 1.5, leg_index: 0, leg_total: 1,
  } as unknown as TradeRow;
  const JOURNAL = { mfe_r: 2.5, mae_r: 0.5, mfe_price: 110, mae_price: 98, excursion_source: '5min' } as unknown as JournalEntry;

  function mount(viewport: Viewport, finePointer: boolean, inputs: Record<string, unknown> = {}) {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        { provide: THEME_STORAGE, useValue: { get: () => 'graphite', set: () => {} } },
        { provide: ViewportService, useValue: viewportStub(viewport, { finePointer }) },
        { provide: CHART_PREFS_STORE, useValue: new Map<string, string>() },
      ],
    });
    const fixture = TestBed.createComponent(TradeChart);
    for (const [k, v] of Object.entries({ data: DATA, trade: ROW, journal: JOURNAL, ...inputs })) {
      fixture.componentRef.setInput(k, v);
    }
    fixture.detectChanges();
    return { fixture, cmp: fixture.componentInstance as unknown as Record<string, () => any> };
  }

  it('measures R from the original stop and keeps the break-even stop as its own level', () => {
    const { cmp } = mount('lg', true);
    expect(cmp['basis']()).toEqual({ entry: 100, risk: 4, dir: 1 });
    expect(cmp['planLevels']()).toMatchObject({ stop: 96, working_stop: 100 });
  });

  it('places the fills and the MFE/MAE boxes of a closed trade', () => {
    const { cmp } = mount('lg', true);
    expect(cmp['markers']().map((m: { kind: string }) => m.kind)).toEqual(['entry', 'exit']);
    expect(cmp['boxes']().map((b: { label: string }) => b.label)).toEqual(['MFE +2.5R', 'MAE −0.5R']);
  });

  it('puts the exit R on the ruler and ticks −1R, 0R and each target', () => {
    const g = mount('lg', true).cmp['ruler']();
    expect(g.dot.r).toBeCloseTo(1.5, 6);
    expect(g.ticks.map((t: { label: string }) => t.label)).toEqual(['−1R', '0R', '+2R', '+3R']);
  });

  it('draws no basis, marks or ruler for a watchlist chart with no trade', () => {
    const { cmp } = mount('lg', true, { trade: null, journal: null });
    expect([cmp['basis'](), cmp['ruler']()]).toEqual([null, null]);
    expect([cmp['markers'](), cmp['boxes']()]).toEqual([[], []]);
  });

  it('compact draws the price pane with the plan and the boxes, no panes and no toolbar layers', () => {
    const { cmp } = mount('lg', true, { compact: true });
    expect(cmp['activeLayers']()).toEqual(['plan']);
    expect(cmp['availableLayers']()).toEqual([]);
    expect(cmp['boxes']()).toHaveLength(2);
  });

  it('repaints a live row tick without re-rendering bars, moving the viewport or recreating the chart', () => {
    const { fixture, cmp } = mount('lg', true);
    const chart = cmp['chart'];
    const render = vi.spyOn(fixture.componentInstance as never, 'render' as never);
    const paintTrade = vi.spyOn(fixture.componentInstance as never, 'paintTrade' as never);
    fixture.componentRef.setInput('trade', { ...ROW, status: 'ACTIVE', closed_at: null, current_price: 107 });
    fixture.detectChanges();
    expect(render).not.toHaveBeenCalled();
    expect(paintTrade).toHaveBeenCalled();
    expect(cmp['chart']).toBe(chart);
    expect(cmp['ruler']().dot.r).toBeCloseTo(1.75, 6);
  });

  it('lists every layer the payload can draw, hidden ones included', () => {
    const { cmp } = mount('lg', true);
    TestBed.inject(ChartPrefs).toggle('rsi');
    expect(cmp['availableLayers']()).toEqual(['plan', 'rsi']);
    expect(cmp['activeLayers']()).not.toContain('rsi');
  });
});

describe('markSpecs and pricePaneReferences (v255 §1.2, §1.3)', () => {
  it('stacks labels on one bar apart and rides a box label on a size-0 marker', () => {
    const specs = markSpecs(
      [{ kind: 'entry', time: 10 as never, price: 100, text: 'BUY 100.00', tone: 'neutral', above: false }],
      [{ kind: 'mae', label: 'MAE −0.5R', estimate: false,
        spec: { time1: 10 as never, time2: 20 as never, price1: 100, price2: 98, fill: 'x', border: '#f00' } }],
      (p) => 200 - p, false, chartPalette());
    expect(specs.map((s) => s.labelOffsetPx)).toEqual([14, 26]);
    expect(specs[1]).toMatchObject({ size: 0, color: '#f00', text: 'MAE −0.5R' });
    expect(specs[0].size).toBeUndefined();
    expect(specs.every((s) => s.textVisible === false)).toBe(true);
  });

  it('leaves labels on different bars where they are', () => {
    const m = (time: number, price: number) =>
      ({ kind: 'entry', time: time as never, price, text: 't', tone: 'up', above: true }) as const;
    const specs = markSpecs([m(10, 100), m(20, 100)], [], (p) => 200 - p, true, chartPalette());
    expect(specs.map((s) => s.labelOffsetPx)).toEqual([-14, -14]);
  });

  it('widens the autoscale by the far box prices and ignores non-finite ones', () => {
    const levels = { entry: 100, stop: 96, target1: 108, target2: null, working_stop: null };
    expect(pricePaneReferences(levels, [90, Number.NaN])).toEqual([100, 96, 108, 90]);
    expect(pricePaneReferences(null, [])).toEqual([]);
  });
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/trade-chart.spec.ts`
Expected: FAIL — `trade` is not an input of `TradeChart`; `markSpecs` and `pricePaneReferences` are not exported.

- [ ] **Step 2: `ChartKey` and the autoscale extras**

In `frontend/src/app/ui/chart/chart-prefs.ts`, below the `ChartLayer` type add:

```ts
/** v255 -- which chart a layer record belongs to; V255-11 stores one per key. */
export type ChartKey = 'trade' | 'ticker' | 'gallery' | 'compact' | 'fullscreen';
```

In `frontend/src/app/ui/chart/price-pane.ts`, add above `createPricePane`:

```ts
/** Every price the price pane must keep in view: the plan levels plus the
 *  far edges of the MFE/MAE boxes (v255 §1.3: a gap MAE box is never clipped). */
export function pricePaneReferences(levels: ChartLevels | null, extra: readonly number[]): number[] {
  return [...planLevelPrices(levels), ...extra.filter((p) => Number.isFinite(p))];
}
```

give `createPricePane` a fifth parameter `extra: () => readonly number[] = () => []` (document it beside `@param levels`: "@param extra a getter for the same reason: the MFE/MAE box prices"), and change its provider to:

```ts
      autoscaleInfoProvider: (base: () => AutoscaleInfo | null) =>
        paneAutoscale(base(), pricePaneReferences(levels(), extra())),
```

- [ ] **Step 3: Wire the R overlay into `TradeChart`**

In `frontend/src/app/ui/chart/trade-chart.ts`:

1. Imports: add `ISeriesPrimitive` to `lightweight-charts`; `JournalEntry`, `TradeRow` to `../../api/models`; `ChartKey` to `./chart-prefs`; `ChartPalette` to `./chart-theme`; and

```ts
import { ExcursionBox, excursionBoxes, excursionPrices } from './excursion-boxes';
import { FillMarker, fillMarkers, stackLabels } from './fill-markers';
import { BoxPrimitive } from './primitives/box-primitive';
import { MarkerPrimitive, MarkerSpec } from './primitives/marker-primitive';
import { RBasis, levelsWithBasis, rAt, rBasis } from './r-basis';
import { rulerGeometry } from './r-ruler';
```

2. Above `@Component`, add the module helpers:

```ts
/** Compact (§1.6): price pane, plan and boxes; no panes, no price overlays. */
const COMPACT_LAYERS: Record<ChartLayer, boolean> = {
  macd: false, rsi: false, keltner: false, volumeProfile: false, plan: true,
};

/** One label line, in CSS px: the stacking gap and the default offset. */
const LABEL_PX = 14;

/** Handoff 15: the exit's R once closed, the live price's R while open. */
function dotR(row: TradeRow, b: RBasis): number | null {
  const price = row.status === 'CLOSED' ? (row.runner_exit_price ?? row.exit_price) : row.current_price;
  return typeof price === 'number' && Number.isFinite(price) ? rAt(price, b) : null;
}

/**
 * v255 §1.2/§1.3 -- fill markers and box labels as marker specs. Labels on
 * the same bar are pushed apart (`stackLabels`); a box label rides a size-0
 * marker at the box's far corner. `textVisible` false on a phone (D5).
 */
export function markSpecs(
  markers: readonly FillMarker[], boxes: readonly ExcursionBox[],
  toY: (price: number) => number | null, textVisible: boolean, palette: ChartPalette,
): MarkerSpec[] {
  const tone = { up: palette.up, down: palette.down, neutral: palette.textMuted };
  const items = [
    ...markers.map((m) => ({ time: m.time as number, price: m.price, color: tone[m.tone], text: m.text, above: m.above, size: null })),
    ...boxes.map((b) => ({ time: b.spec.time1 as number, price: b.spec.price2, color: b.spec.border, text: b.label,
      above: b.spec.price2 > b.spec.price1, size: 0 })),
  ];
  const offsets = items.map(() => 0);
  for (const time of new Set(items.map((it) => it.time))) {
    const idx = items.flatMap((it, i) => (it.time === time ? [i] : []));
    const y = (i: number) => toY(items[i].price) ?? 0;
    const stacked = stackLabels(idx.map((i) => y(i) + (items[i].above ? -LABEL_PX : LABEL_PX)), LABEL_PX);
    idx.forEach((i, k) => { offsets[i] = stacked[k] - y(i); });
  }
  return items.map((it, i) => ({
    time: it.time, price: it.price, color: it.color, outline: palette.surface, text: it.text,
    textVisible, labelOffsetPx: offsets[i], ...(it.size === null ? {} : { size: it.size }),
  }));
}
```

3. In the class, below `readonly data`, add:

```ts
  /** v255: the row behind the chart -- R basis, fills, ruler (Handoff 8). */
  readonly trade = input<TradeRow | null>(null);
  /** Closed trades: the stored excursion prices for the MFE/MAE boxes (D2). */
  readonly journal = input<JournalEntry | null>(null);
  /** The TP1 fill instant, first PARTIAL event's `at` (Handoff 8). */
  readonly partialAt = input<string | null>(null);
  /** §1.6: price pane, strip and ruler only. Set once by the host. */
  readonly compact = input(false);
  /** Which chart this is; V255-11 keys the layer prefs on it. */
  readonly chartKey = input<ChartKey>('trade');

  private marks: ISeriesPrimitive<Time>[] = [];
  /** Far box prices the autoscale provider reads every frame. */
  private extraPrices: number[] = [];

  /** The layer record this chart obeys. */
  protected readonly visible = computed(() => (this.compact() ? COMPACT_LAYERS : this.prefs.visible()));
  protected readonly basis = computed(() => rBasis(this.trade()));
  /** D1 / Handoff 8: stop at the original stop, a trailed stop its own line. */
  protected readonly planLevels = computed(() => {
    const levels = this.data()?.levels;
    return levels ? levelsWithBasis(levels, this.trade()) : null;
  });
  protected readonly markers = computed<FillMarker[]>(() => {
    const data = this.data();
    const row = this.trade();
    return data && row ? fillMarkers(row, this.basis(), data.ohlcv, this.partialAt()) : [];
  });
  protected readonly boxes = computed<ExcursionBox[]>(() => {
    this.theme.theme(); // box colours come from the palette
    const data = this.data();
    const row = this.trade();
    return data && row ? excursionBoxes(row, this.journal(), chartPalette(), data.ohlcv) : [];
  });
  protected readonly ruler = computed(() => {
    const b = this.basis();
    const levels = this.planLevels();
    const row = this.trade();
    return b && levels && row ? rulerGeometry(b, levels, dotR(row, b)) : null;
  });

  /** What this payload can draw, hidden or not: the toolbar's toggles (V255-11). */
  readonly availableLayers = computed<ChartLayer[]>(() => {
    const data = this.data();
    if (!data || this.compact()) return [];
    const layers: ChartLayer[] = [];
    if (data.levels) layers.push('plan');
    if (data.indicators.rsi) layers.push('rsi');
    if (data.indicators.macd) layers.push('macd');
    if (data.indicators.kc) layers.push('keltner');
    if (data.volume_profile.length > 0) layers.push('volumeProfile');
    return layers;
  });
```

4. In `activeLayers`, replace `const visible = this.prefs.visible();` with `const visible = this.visible();`. In the second constructor effect, replace `const visible = this.prefs.visible();` with `const visible = this.visible();`. In `restyle()`, replace `this.prefs.visible()` with `this.visible()`. Update the `prefs` field's docstring: the record is now read through `visible`, which compact overrides.

5. In the constructor, after the second effect, add:

```ts
    // v255: the R overlay follows the trade row, which every live quote
    // rewrites. It repaints alone -- no setData, no fitContent, no rebuild --
    // so the viewport stays where the reader left it (Review Focus 3).
    effect(() => {
      this.planLevels();
      this.basis();
      this.markers();
      this.boxes();
      const visible = this.visible();
      untracked(() => this.paintTrade(visible));
    });
```

and in `destroyRef.onDestroy` add `this.marks = [];` before `this.chart?.remove();`.

6. In `create()`, pass the extras getter: `createPricePane(chart, palette, () => this.levels, PANE_PRICE, () => this.extraPrices)`.

7. In `render()`'s `if (!data)` branch add `this.clearMarks();` before `return`. At the end of `paintLayers` add `this.renderMarks();` (a theme flip repaints them too).

8. In `renderPlan`, replace `this.levels = planVisible ? data.levels : null;` with `this.levels = planVisible ? this.planLevels() : null;` and pass the basis through:

```ts
    this.planLines?.render(
      this.levels,
      chartPalette(),
      first.t as UTCTimestamp,
      last.t as UTCTimestamp,
      this.basis(),
    );
```

9. Add the methods below `renderPlan`:

```ts
  /** The R overlay alone: plan lines with R, fills and boxes. */
  private paintTrade(visible: Record<ChartLayer, boolean>): void {
    const data = this.data();
    if (!data || !this.candles) return;
    this.renderPlan(data, visible.plan);
    this.renderMarks();
  }

  /** Removed and redrawn every time, like `PlanLines` -- at most a dozen objects. */
  private renderMarks(): void {
    const candles = this.candles;
    this.clearMarks();
    if (!candles) return;
    const boxes = this.boxes();
    this.extraPrices = excursionPrices(boxes);
    const specs = markSpecs(this.markers(), boxes, (p) => candles.priceToCoordinate(p), true, chartPalette());
    this.marks = [...boxes.map((b) => new BoxPrimitive(b.spec)), ...specs.map((s) => new MarkerPrimitive(s))];
    for (const mark of this.marks) candles.attachPrimitive(mark);
  }

  private clearMarks(): void {
    for (const mark of this.marks) this.candles?.detachPrimitive(mark);
    this.marks = [];
    this.extraPrices = [];
  }
```

- [ ] **Step 4: Run the task's specs**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/trade-chart.spec.ts --include src/app/ui/chart/plan-lines.spec.ts --include src/app/ui/chart/chart-prefs.spec.ts --include src/app/workspaces/trades/why/plan-chart.spec.ts`
Expected: PASS, 0 failed (the existing `TradeChart` cases still pass: no `trade` means no basis, no marks, today's plan titles).

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/chart/price-pane.ts frontend/src/app/ui/chart/chart-prefs.ts
git commit -m "feat(ui): price pane autoscale keeps MFE/MAE box prices in view; ChartKey type (V255-9)"
git add frontend/src/app/ui/chart/trade-chart.ts frontend/src/app/ui/chart/trade-chart.spec.ts
git commit -m "feat(ui): trade chart R overlay -- plan R from the original stop, fills, MFE/MAE boxes, ruler geometry (V255-9)"
```

### Task V255-9b: `TradeChart` crosshair surfaces: strip, card, ruler, phone strip, touch wiring

**Model:** sonnet — template and event wiring over V255-8/8b/9 with every name fixed; the phone rule (D5) and the touch-scroll rule are spelled out and tested.

**Files:**
- Modify: `frontend/src/app/ui/chart/trade-chart.ts`
- Modify: `frontend/src/app/ui/chart/trade-chart.spec.ts`
- Modify (created by V252-10): `frontend/src/app/ui/chart/trade-chart.component.scss`

**Interfaces:**
- Consumes: V255-5 `planStripText`; V255-7 `RRuler`; V255-8 `crosshairFields`, `CrosshairFields`, `cardSide`, `ChartInfoStrip`, `ChartCard`, `CARD_WIDTH_PX`; V255-8b `TouchCrosshair`; V255-9 `basis`, `planLevels`, `markers`, `boxes`, `ruler`, `visible`, `paintTrade`, `renderMarks`, `markSpecs(…, textVisible, …)`; V254-2 `ViewportService.finePointer`, `isPhone`.
- Produces (V255-10, V255-12, V255-13 rely on): template order `sb-chart-info-strip` → `.plot` (the `#host` canvas plus `sb-chart-card`) → `sb-r-ruler`; protected `rOnPlot: Signal<boolean>` (`!isPhone`), `planStrip: Signal<string | null>`, `crosshair: WritableSignal<CrosshairFields | null>`, `card: Signal<{x; y; side}>`, `showStrip`, `showCard`; private `onCrosshair(param)`, `crosshairAtX(x)`, `clearCrosshair()`, `barAt(time)`, `fieldsAt(bar)`; private `touch: TouchCrosshair | null`.

Rules: phone (`isPhone`, D5): `rOnPlot` false; plan tags keep plain titles (`PlanLines.render(…, rOnPlot)`), marker and box text are hidden on the plot (`markSpecs(…, textVisible = rOnPlot)`), and the plan R, marker text and box labels go to the strip. The strip shows when compact, on a coarse pointer, or at a phone width (a mouse on a narrow window still needs the strip, because the labels left the plot); the card only on a fine pointer, not compact, not phone. On a coarse pointer the chart's own touch drags are off (`handleScroll` horz/vert false; pinch zoom stays), `TouchCrosshair` drives the crosshair, and the host gets `touch-action: pan-y` so a vertical swipe scrolls the page (spec §1.4). The `#host` element stays outside every `@if`, so the chart is still created once.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/ui/chart/trade-chart.spec.ts`, append inside the `describe('TradeChart speaks R (v255 §1)', …)` block V255-9 added, after its last `it` (the cases reuse its `mount`, `day`, `ROW`):

```ts
  it('writes the plan with R into the strip, the break-even stop as its own entry', () => {
    const { cmp } = mount('lg', true);
    expect(cmp['rOnPlot']()).toBe(true);
    expect(cmp['planStrip']()).toContain('SL 96.00 −1R');
    expect(cmp['planStrip']()).toContain('BE 100.00 0R');
    expect(cmp['planStrip']()).not.toContain('EXIT');
  });

  it('moves plan R, marker text and box labels off the plot into the strip on a phone (D5)', () => {
    const { fixture, cmp } = mount('xs', false);
    expect(cmp['rOnPlot']()).toBe(false);
    const strip = cmp['planStrip']() as string;
    expect(strip).toContain('SL 96.00 −1R');
    expect(strip).toContain('EXIT');
    expect(strip).toContain('MFE +2.5R');
    expect([cmp['showStrip'](), cmp['showCard']()]).toEqual([true, false]);
    expect((fixture.nativeElement as HTMLElement).querySelector('sb-chart-info-strip .plan')?.textContent).toContain('MFE +2.5R');
  });

  it('keeps the strip for a mouse on a phone-width window, and drops the card there', () => {
    const { cmp } = mount('xs', true);
    expect([cmp['showStrip'](), cmp['showCard']()]).toEqual([true, false]);
  });

  it('reads the bar under the desktop crosshair into the card and clears it off the bars', () => {
    const { fixture, cmp } = mount('lg', true);
    const move = (p: unknown) => (cmp['onCrosshair'] as unknown as (p: unknown) => void).call(fixture.componentInstance, p);
    move({ time: day(9), point: { x: 50, y: 20 }, seriesData: new Map() });
    fixture.detectChanges();
    const f = cmp['crosshair']();
    expect(f.rFromEntry).toBeCloseTo(0.9, 6);
    expect([f.holdDay, f.holdTotal]).toEqual([7, 8]);
    expect([cmp['card']().x, cmp['card']().y]).toEqual([50, 20]);
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('.plot sb-chart-card')).not.toBeNull();
    expect(el.querySelector('sb-chart-info-strip')).toBeNull();
    move({ time: undefined, point: undefined, seriesData: new Map() });
    expect(cmp['crosshair']()).toBeNull();
  });

  it('renders the ruler under the plot and the strip above it on touch', () => {
    const { fixture } = mount('md', false);
    const el = fixture.nativeElement as HTMLElement;
    const order = [...el.children].map((c) => c.tagName.toLowerCase() === 'div' ? c.className : c.tagName.toLowerCase());
    expect(order).toEqual(['sb-chart-info-strip', 'plot', 'sb-r-ruler']);
  });

  it('hands the crosshair to the long-press gesture on a coarse pointer only', () => {
    expect(mount('md', false).cmp['touch']).not.toBeNull();
    TestBed.resetTestingModule();
    expect(mount('lg', true).cmp['touch']).toBeNull();
  });

  it('clears a pinned touch crosshair', () => {
    const { fixture, cmp } = mount('md', false);
    (cmp['crosshair'] as unknown as { set(v: unknown): void }).set({ date: 'x' });
    (cmp['clearCrosshair'] as unknown as () => void).call(fixture.componentInstance);
    expect(cmp['crosshair']()).toBeNull();
  });
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/trade-chart.spec.ts`
Expected: FAIL — `rOnPlot`, `planStrip`, `showStrip`, `onCrosshair` and `touch` do not exist; the template has no strip or ruler.

- [ ] **Step 2: Signals, template and phone rule**

In `frontend/src/app/ui/chart/trade-chart.ts`:

1. Imports: add `signal` to `@angular/core`; `ChartBar` to `../../api/models`; `planStripText` to the `./r-basis` import; `RRuler` to the `./r-ruler` import; and

```ts
import { ViewportService } from '../breakpoints';
import { CARD_WIDTH_PX, ChartCard, ChartInfoStrip } from './chart-info';
import { CrosshairFields, cardSide, crosshairFields } from './crosshair-info';
import { TouchCrosshair } from './touch-crosshair';
```

2. In `@Component`, add `imports: [ChartInfoStrip, ChartCard, RRuler],` and replace `template` with:

```ts
  template: `
    @if (showStrip()) { <sb-chart-info-strip [fields]="crosshair()" [planStrip]="planStrip()" /> }
    <div class="plot">
      <div #host class="host"></div>
      @if (showCard()) {
        @if (crosshair(); as f) {
          <sb-chart-card [fields]="f" [x]="card().x" [y]="card().y" [side]="card().side" />
        }
      }
    </div>
    @if (ruler(); as g) { <sb-r-ruler [geometry]="g" /> }
  `,
```

(`styleUrl` stays as V252-10 left it.)

3. In the class, below V255-9's `ruler`, add:

```ts
  private readonly viewport = inject(ViewportService);
  private touch: TouchCrosshair | null = null;

  /** D5: on a phone the R labels, marker and box text leave the plot. */
  protected readonly rOnPlot = computed(() => !this.viewport.isPhone());
  /** The plan with R; on a phone also the text the plot leaves out. */
  protected readonly planStrip = computed(() => {
    const levels = this.planLevels();
    const plan = levels ? planStripText(levels, this.basis()) : null;
    const extras = this.rOnPlot() ? [] : [...this.markers().map((m) => m.text), ...this.boxes().map((b) => b.label)];
    return [plan, ...extras].filter((s): s is string => !!s).join(' · ') || null;
  });
  protected readonly crosshair = signal<CrosshairFields | null>(null);
  protected readonly card = signal<{ x: number; y: number; side: 'left' | 'right' }>({ x: 0, y: 0, side: 'right' });
  protected readonly showStrip = computed(
    () => this.compact() || !this.viewport.finePointer() || this.viewport.isPhone());
  protected readonly showCard = computed(
    () => !this.compact() && this.viewport.finePointer() && !this.viewport.isPhone());
```

4. In V255-9's repaint effect add `this.rOnPlot();` beside the other tracked reads. In `renderPlan`, add `this.rOnPlot(),` after `this.basis(),` in the `planLines.render(…)` call. In `renderMarks`, replace the `true` argument of `markSpecs` with `this.rOnPlot()`.

- [ ] **Step 3: Crosshair events and touch**

1. In `create()`, replace `chart.subscribeCrosshairMove((param) => this.updateCrosshairLegend(param));` with `chart.subscribeCrosshairMove((param) => this.onCrosshair(param));` and append at the end:

```ts
    // §1.4: on touch, a horizontal drag moves the crosshair and a vertical
    // one scrolls the page (host `touch-action: pan-y`); pinch still zooms.
    if (!this.viewport.finePointer()) {
      chart.applyOptions({ handleScroll: { horzTouchDrag: false, vertTouchDrag: false } });
      this.touch = new TouchCrosshair(element, {
        show: (x) => this.crosshairAtX(x),
        move: (x) => this.crosshairAtX(x),
        clear: () => this.clearCrosshair(),
      });
    }
```

2. In `destroyRef.onDestroy` add `this.touch?.destroy(); this.touch = null;` before `this.chart?.remove();`. In `render()`'s `if (!data)` branch add `this.crosshair.set(null);` before `return`.

3. Add the methods after `clearMarks`:

```ts
  private barAt(time: Time | null | undefined): ChartBar | null {
    if (time === null || time === undefined) return null;
    return this.data()?.ohlcv.find((bar) => bar.t === time) ?? null;
  }

  private fieldsAt(bar: ChartBar): CrosshairFields {
    return crosshairFields(bar, this.trade(), this.basis(), this.planLevels());
  }

  /** The legend readout plus the card/strip fields for the bar under the crosshair. */
  private onCrosshair(param: MouseEventParams<Time>): void {
    this.updateCrosshairLegend(param);
    const bar = this.barAt(param.time);
    this.crosshair.set(bar ? this.fieldsAt(bar) : null);
    if (!bar || !param.point) return;
    const width = this.host().nativeElement.clientWidth;
    this.card.set({ x: param.point.x, y: param.point.y, side: cardSide(param.point.x, width, CARD_WIDTH_PX) });
  }

  /** Touch: the gesture says where; the fields are read here, not from the event. */
  private crosshairAtX(x: number): void {
    const chart = this.chart;
    const candles = this.candles;
    const bar = this.barAt(chart?.timeScale().coordinateToTime(x));
    if (!chart || !candles || !bar) return;
    chart.setCrosshairPosition(bar.c, bar.t as UTCTimestamp, candles);
    this.crosshair.set(this.fieldsAt(bar));
  }

  private clearCrosshair(): void {
    this.chart?.clearCrosshairPosition();
    this.crosshair.set(null);
  }
```

4. Replace the content of `frontend/src/app/ui/chart/trade-chart.component.scss` with:

```scss
@use 'sb' as *;

/* v255: strip above, plot, ruler below; the plot takes what is left. */
:host {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-width: 0;
}

.plot {
  position: relative;
  flex: 1 1 auto;
  min-height: 0;
}

.host {
  width: 100%;
  height: 100%;
}

@include coarse-pointer {
  .host { touch-action: pan-y; }
}
```

- [ ] **Step 4: Run the task's specs**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/trade-chart.spec.ts --include src/app/workspaces/trades/why/plan-chart.spec.ts --include src/app/workspaces/watchlist/ticker-detail.spec.ts`
Expected: PASS, 0 failed. `ticker-detail` and `plan-chart` pass no `trade`, so they get no basis, no strip text and no ruler; on jsdom's coarse default (`finePointer` false) the strip element is present but empty.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/chart/trade-chart.ts frontend/src/app/ui/chart/trade-chart.spec.ts \
  frontend/src/app/ui/chart/trade-chart.component.scss
git commit -m "feat(ui): trade chart info strip, crosshair card, R ruler, phone strip and touch crosshair (V255-9b)"
```

