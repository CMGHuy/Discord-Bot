# v255 Part 2b — Chart geometry: MFE/MAE boxes and the R ruler

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v255-chart-visualizations-design.md](../specs/2026-11-26-v255-chart-visualizations-design.md)
**Index:** [2026-11-29-v255-chart-visualizations_0-index.md](2026-11-29-v255-chart-visualizations_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Review Focus`, `## Parallelisation`, the task ledger and the `## Handoff` decisions bind the task below.

Task V255-7 (ledger Part 2), moved out of [`_2-chart-geometry.md`](2026-11-29-v255-chart-visualizations_2-chart-geometry.md) so neither file passes 1500 lines; run it after V255-6. Frontend runs are narrow: `node frontend/scripts/ng-test.mjs frontend --include src/app/<path>.spec.ts`. No full suite; CI runs it.

# Phase 3 (cont.) — MFE/MAE boxes and the R ruler

### Task V255-7: MFE/MAE boxes and the R ruler

**Model:** sonnet — two pure geometry functions with fixed rules (spec §1.3, §1.5, Handoff 6 and 15), one presentational component, one additive dash option on the box primitive.

**Files:**
- Create: `frontend/src/app/ui/chart/excursion-boxes.ts`
- Create: `frontend/src/app/ui/chart/excursion-boxes.spec.ts`
- Create: `frontend/src/app/ui/chart/r-ruler.ts`
- Create: `frontend/src/app/ui/chart/r-ruler.component.scss`
- Create: `frontend/src/app/ui/chart/r-ruler.spec.ts`
- Modify: `frontend/src/app/ui/chart/primitives/box-primitive.ts` (`BoxSpec.dash?`, `BoxRenderer.draw`) — not in the ledger row; additive, no other v255 task edits this file
- Modify: `frontend/src/app/ui/chart/primitives/box-primitive.spec.ts`

**Interfaces:**
- Consumes: V255-4 `JournalEntry.mfe_price?`/`mae_price?`; `mfe_r`, `mae_r` (MAE a positive magnitude), `excursion_source?`; V255-5 `RBasis`, `rAt`, `rLabel`; V255-6 `barTimeFor`, `stackLabels`; `EXCURSION_EST_LABEL`.
- Produces (exact shapes in Steps 2 and 4; V255-9 consumes): `ExcursionBox`; `excursionBoxes(row, journal, palette, bars = [])` — closed rows only, entry bar to exit bar, a null price or R or an R that rounds to `0.0` draws no box, `MFE ≈ +1.4R est. (daily bars)` for any `excursion_source === 'daily'` row (Handoff 6). **`bars` is an optional fourth parameter beyond the ledger's three:** box corners must sit on bar times for `timeToCoordinate`, so V255-9 passes `data.ohlcv`; without bars the corners are raw epochs. `excursionPrices(boxes)` (far prices for the autoscale, so a gap MAE widens the pane); `RulerTick`, `RulerGeometry`, `rulerGeometry(b, levels, dotR)` (null when no target sits above entry); `RRuler` (`sb-r-ruler`, `geometry` input); `BoxSpec.dash?: readonly number[]`.

The dot's R is the caller's (Handoff 15): `rAt(current_price)` for an open trade, `rAt(runner_exit_price ?? exit_price)` for a closed one in a detail view. V255-9 computes it.

- [ ] **Step 1: Write the failing box test and the dash test**

Create `frontend/src/app/ui/chart/excursion-boxes.spec.ts`:

```ts
import { describe, expect, it } from 'vitest';

import { ChartBar, JournalEntry, TradeRow } from '../../api/models';
import { ChartPalette } from './chart-theme';
import { excursionBoxes, excursionPrices } from './excursion-boxes';

/* v255 §1.3 / D2: boxes are drawn from prices the server stores, closed
 * trades only; a zero or null value draws nothing, never a zero-height box. */

const PALETTE = { up: 'up', down: 'down' } as ChartPalette;
const T0 = 1_767_225_600; // 2026-01-01T00:00:00Z
const BARS: ChartBar[] = Array.from({ length: 10 }, (_, i) => ({ t: T0 + i * 86_400, o: 1, h: 1, l: 1, c: 1, v: 1 }));
const row = (o: Partial<TradeRow> = {}) => ({ id: 'p1', status: 'CLOSED', direction: 'bullish', entry: 100,
  risk_stop: 96, stop_loss: 96, opened_at: '2026-01-02T15:00:00Z', closed_at: '2026-01-07T16:00:00Z', ...o }) as TradeRow;
const journal = (o: Partial<JournalEntry> = {}) => ({ mfe_r: 1.4, mae_r: 0.3, mfe_price: 105.6, mae_price: 98.8,
  excursion_source: 'hourly', ...o }) as JournalEntry;

describe('excursionBoxes (v255 §1.3)', () => {
  it('draws a dashed mint MFE box and a coral MAE box from the stored prices, entry bar to exit bar', () => {
    const [mfe, mae] = excursionBoxes(row(), journal(), PALETTE, BARS);
    expect(mfe).toEqual({ kind: 'mfe', label: 'MFE +1.4R', estimate: false, spec: {
      time1: T0 + 86_400, time2: T0 + 6 * 86_400, price1: 100, price2: 105.6,
      fill: 'rgba(0, 0, 0, 0)', border: 'up', dash: [4, 3] } });
    expect(mae.label).toBe('MAE −0.3R');
    expect(mae.spec).toMatchObject({ price1: 100, price2: 98.8, border: 'down' });
  });

  it('mirrors a short: MFE below entry, MAE above', () => {
    const [mfe, mae] = excursionBoxes(row({ direction: 'bearish', risk_stop: 104 }),
      journal({ mfe_price: 94.4, mae_price: 101.2 }), PALETTE, BARS);
    expect([mfe.spec.price2, mae.spec.price2]).toEqual([94.4, 101.2]);
  });

  it('draws nothing for a zero or null value', () => {
    expect(excursionBoxes(row(), journal({ mae_r: 0, mae_price: 100 }), PALETTE, BARS).map((b) => b.kind)).toEqual(['mfe']);
    expect(excursionBoxes(row(), journal({ mae_r: 0.04, mae_price: 99.84 }), PALETTE, BARS).map((b) => b.kind)).toEqual(['mfe']);
    expect(excursionBoxes(row(), journal({ mfe_price: null }), PALETTE, BARS).map((b) => b.kind)).toEqual(['mae']);
    expect(excursionBoxes(row(), journal({ mfe_price: undefined, mae_price: undefined }), PALETTE, BARS)).toEqual([]);
    expect(excursionBoxes(row(), null, PALETTE, BARS)).toEqual([]);
  });

  it('extends a gap MAE box past the stop and hands its price to the autoscale', () => {
    const boxes = excursionBoxes(row(), journal({ mae_r: 1.4, mae_price: 94.4 }), PALETTE, BARS);
    expect(boxes[1].spec.price2).toBeLessThan(96);
    expect(excursionPrices(boxes)).toEqual([105.6, 94.4]);
  });

  it('marks a daily-sourced row as an estimate with the existing wording', () => {
    const [mfe] = excursionBoxes(row(), journal({ excursion_source: 'daily' }), PALETTE, BARS);
    expect(mfe.label).toBe('MFE ≈ +1.4R est. (daily bars)');
    expect(mfe.estimate).toBe(true);
  });

  it('draws no box for an open trade, even with a journal', () => {
    for (const status of ['ACTIVE', 'PARTIAL', 'PENDING']) {
      expect(excursionBoxes(row({ status, closed_at: null }), journal(), PALETTE, BARS)).toEqual([]);
    }
  });

  it('uses raw epochs without bars, and drops a trade whose entry is outside the frame', () => {
    expect(excursionBoxes(row(), journal(), PALETTE)[0].spec.time1).toBe(Date.parse('2026-01-02T15:00:00Z') / 1000);
    expect(excursionBoxes(row({ opened_at: '2025-12-01T15:00:00Z' }), journal(), PALETTE, BARS)).toEqual([]);
  });
});
```

Append to `describe('BoxPrimitive', …)` in `frontend/src/app/ui/chart/primitives/box-primitive.spec.ts`:

```ts
  it('dashes the outline when asked, scaled to the pixel ratio, then resets it (v255)', () => {
    const primitive = new BoxPrimitive({ ...SPEC, dash: [4, 3] });
    attach(primitive, { x1: 10, x2: 50, y1: 20, y2: 60 });
    const { context, target } = drawTarget();
    const setLineDash = vi.fn();
    Object.assign(context, { setLineDash });
    (primitive.paneViews()[0].renderer() as { draw(t: unknown): void }).draw(target);
    expect(setLineDash.mock.calls).toEqual([[[8, 6]], [[]]]);
    expect(context.strokeRect).toHaveBeenCalled();
  });
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/excursion-boxes.spec.ts --include src/app/ui/chart/primitives/box-primitive.spec.ts`
Expected: FAIL — cannot resolve `./excursion-boxes`; `dash` is not a known property of `BoxSpec`.

- [ ] **Step 2: Dash option and `excursion-boxes.ts`**

In `frontend/src/app/ui/chart/primitives/box-primitive.ts`, add to `BoxSpec` after `background?`:

```ts
  /** v255: outline dash pattern in CSS px (`[4, 3]`); solid when absent. */
  dash?: readonly number[];
```

and in `BoxRenderer.draw` replace the stroke lines with:

```ts
      context.strokeStyle = this.box.border;
      context.lineWidth = 1 * horizontalPixelRatio;
      if (this.box.dash) context.setLineDash(this.box.dash.map((d) => d * horizontalPixelRatio));
      context.strokeRect(left, top, right - left, bottom - top);
      if (this.box.dash) context.setLineDash([]);
```

Create `frontend/src/app/ui/chart/excursion-boxes.ts`:

```ts
import { UTCTimestamp } from 'lightweight-charts';

import { ChartBar, JournalEntry, TradeRow } from '../../api/models';
import { EXCURSION_EST_LABEL } from '../excursion-estimate';
import { ChartPalette } from './chart-theme';
import { barTimeFor } from './fill-markers';
import { BoxSpec } from './primitives/box-primitive';
import { rLabel } from './r-basis';

/**
 * v255 §1.3 / D2 -- MFE/MAE boxes from the server's stored prices (same stop
 * as `mfe_r`/`mae_r`); open trades get none. Any daily-sourced figure is an
 * estimate here (Handoff 6), wider than `isDailyEstimate`'s rule.
 */
export interface ExcursionBox {
  kind: 'mfe' | 'mae';
  spec: BoxSpec;
  label: string;
  estimate: boolean;
}

const DASH: readonly number[] = [4, 3];
const CLEAR = 'rgba(0, 0, 0, 0)';
/** An R that prints as 0.0R draws no box (§1.3: zero draws nothing). */
const ZERO_R = 0.05;

const finite = (x: number | null | undefined): x is number => typeof x === 'number' && Number.isFinite(x);

function edgeTime(iso: string, bars: readonly ChartBar[]): UTCTimestamp | null {
  if (bars.length) return barTimeFor(iso, bars);
  const ts = Date.parse(iso) / 1000;
  return Number.isFinite(ts) ? (ts as UTCTimestamp) : null;
}

export function excursionBoxes(
  row: TradeRow, journal: JournalEntry | null, palette: ChartPalette, bars: readonly ChartBar[] = [],
): ExcursionBox[] {
  if (row.status !== 'CLOSED' || !journal || !finite(row.entry) || !row.opened_at || !row.closed_at) return [];
  const time1 = edgeTime(row.opened_at, bars);
  const time2 = edgeTime(row.closed_at, bars);
  if (time1 === null || time2 === null) return [];
  const entry = row.entry;
  const estimate = journal.excursion_source === 'daily';
  const box = (kind: 'mfe' | 'mae', r: number | null, price: number | null | undefined, border: string) => {
    if (!finite(r) || !finite(price) || Math.abs(r) < ZERO_R || price === entry) return null;
    const head = `${kind.toUpperCase()}${estimate ? ' ≈' : ''} ${rLabel(kind === 'mfe' ? r : -r, { fixed: true })}`;
    const spec: BoxSpec = { time1, time2, price1: entry, price2: price, fill: CLEAR, border, dash: DASH };
    return { kind, spec, label: estimate ? `${head} ${EXCURSION_EST_LABEL}` : head, estimate };
  };
  return [
    box('mfe', journal.mfe_r, journal.mfe_price, palette.up),
    box('mae', journal.mae_r, journal.mae_price, palette.down),
  ].filter((b): b is ExcursionBox => b !== null);
}

export function excursionPrices(boxes: readonly ExcursionBox[]): number[] {
  return boxes.map((b) => b.spec.price2);
}
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/excursion-boxes.spec.ts --include src/app/ui/chart/primitives/box-primitive.spec.ts --include src/app/ui/chart/plan-lines.spec.ts`
Expected: PASS.

- [ ] **Step 3: Write the failing ruler test**

Create `frontend/src/app/ui/chart/r-ruler.spec.ts`:

```ts
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { ChartLevels } from '../../api/models';
import { componentCss } from '../testing/component-css';
import { RRuler, rulerGeometry } from './r-ruler';

/* v255 §1.5: a 14px bar from −1R (original stop) to the last target; the dot
 * clamps to an end with its value when it runs past. */

const B = { entry: 100, risk: 4, dir: 1 as const };
const LEVELS: ChartLevels = { entry: 100, stop: 96, target1: 108, target2: 114, working_stop: null };

describe('rulerGeometry', () => {
  it('ticks at −1R, 0R and each target, scaled to the last target', () => {
    const g = rulerGeometry(B, LEVELS, null)!;
    expect(g.ticks.map((t) => [t.r, t.label])).toEqual([[-1, '−1R'], [0, '0R'], [2, '+2R'], [3.5, '+3.5R']]);
    expect(g.ticks.map((t) => Math.round(t.pct * 100) / 100)).toEqual([0, 22.22, 66.67, 100]);
    expect(g.dot).toBeNull();
  });

  it('places the dot at −1R, 0R and the last target without overflow', () => {
    expect(rulerGeometry(B, LEVELS, -1)!.dot).toEqual({ pct: 0, r: -1, overflow: null, label: '−1R' });
    expect(rulerGeometry(B, LEVELS, 0)!.dot?.pct).toBeCloseTo(100 / 4.5);
    expect(rulerGeometry(B, LEVELS, 3.5)!.dot).toMatchObject({ pct: 100, overflow: null });
  });

  it('clamps past either end with a marker and the value', () => {
    expect(rulerGeometry(B, LEVELS, -1.4)!.dot).toEqual({ pct: 0, r: -1.4, overflow: 'low', label: '◄ −1.4R' });
    expect(rulerGeometry(B, LEVELS, 4.2)!.dot).toEqual({ pct: 100, r: 4.2, overflow: 'high', label: '+4.2R ►' });
  });

  it('works on a short, and drops a duplicate target tick', () => {
    const short = rulerGeometry({ entry: 100, risk: 5, dir: -1 }, { ...LEVELS, stop: 105, target1: 90, target2: 90 }, null)!;
    expect(short.ticks.map((t) => t.r)).toEqual([-1, 0, 2]);
  });

  it('has no ruler without a target above entry', () => {
    expect(rulerGeometry(B, { ...LEVELS, target1: null, target2: null }, 1)).toBeNull();
    expect(rulerGeometry(B, { ...LEVELS, target1: 98, target2: null }, 1)).toBeNull();
  });
});

describe('RRuler', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  const render = (dotR: number | null) => {
    const fixture = TestBed.createComponent(RRuler);
    fixture.componentRef.setInput('geometry', rulerGeometry(B, LEVELS, dotR));
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  };

  it('draws ticks, labels and the dot, and names itself', () => {
    const el = render(1.2);
    expect(el.querySelectorAll('.tick')).toHaveLength(4);
    expect([...el.querySelectorAll('.label')].map((l) => l.textContent?.trim())).toEqual(['−1R', '0R', '+2R', '+3.5R']);
    expect(parseFloat((el.querySelector('.dot') as HTMLElement).style.left)).toBeCloseTo(48.89, 1);
    expect(el.querySelector('.track')?.getAttribute('aria-label')).toBe('R progress from −1R to +3.5R, at +1.2R');
  });

  it('flags an overflowing dot', () => {
    const el = render(-1.4);
    expect(el.querySelector('.dot')?.classList).toContain('overflow');
    expect(el.querySelector('.dot-label')?.textContent?.trim()).toBe('◄ −1.4R');
  });

  it('renders nothing without geometry', () => {
    const fixture = TestBed.createComponent(RRuler);
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).querySelector('.track')).toBeNull();
  });

  it('is a 14px track (spec §1.5)', () => {
    expect(componentCss('app/ui/chart/r-ruler.ts')).toMatch(/\.track\s*\{[^}]*height:\s*14px/);
  });
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/r-ruler.spec.ts`
Expected: FAIL — cannot resolve `./r-ruler`.

- [ ] **Step 4: Implement the ruler**

Create `frontend/src/app/ui/chart/r-ruler.ts`:

```ts
import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { ChartLevels } from '../../api/models';
import { stackLabels } from './fill-markers';
import { RBasis, rAt, rLabel } from './r-basis';

/**
 * v255 §1.5 -- the trade between its original stop (−1R) and last target.
 * Past either end the dot clamps and prints its value, so a gap through the
 * stop never reads −1R. On a phone it carries R the plot leaves out (D5).
 */
export interface RulerTick { r: number; pct: number; label: string; }
export interface RulerGeometry {
  ticks: RulerTick[];
  dot: { pct: number; r: number; overflow: 'low' | 'high' | null; label: string } | null;
}

const LO = -1;
const EPS = 1e-6;
/** Minimum distance between tick labels, in % of the track. */
const LABEL_GAP_PCT = 9;

const finite = (x: number | null): x is number => x !== null && Number.isFinite(x);
const round2 = (r: number) => Math.round(r * 100) / 100;

function dotFor(r: number, hi: number, pctOf: (r: number) => number): RulerGeometry['dot'] {
  if (r < LO - EPS) return { pct: 0, r, overflow: 'low', label: `◄ ${rLabel(r)}` };
  if (r > hi + EPS) return { pct: 100, r, overflow: 'high', label: `${rLabel(r)} ►` };
  return { pct: Math.min(100, Math.max(0, pctOf(r))), r, overflow: null, label: rLabel(r) };
}

export function rulerGeometry(b: RBasis, levels: ChartLevels, dotR: number | null): RulerGeometry | null {
  const targets = [levels.target1, levels.target2].filter(finite).map((p) => round2(rAt(p, b))).filter((r) => r > 0);
  if (!targets.length) return null;
  const hi = Math.max(...targets);
  const pctOf = (r: number) => ((r - LO) / (hi - LO)) * 100;
  const rs = [...new Set([LO, 0, ...targets])].sort((x, y) => x - y);
  const ticks = rs.map((r) => ({ r, pct: pctOf(r), label: rLabel(r) }));
  return { ticks, dot: finite(dotR) ? dotFor(dotR, hi, pctOf) : null };
}

/** Tick labels pushed apart, then shifted back inside the track. */
function labelLefts(pcts: readonly number[]): number[] {
  const stacked = stackLabels(pcts, LABEL_GAP_PCT);
  const over = Math.max(0, (stacked.at(-1) ?? 0) - 100);
  return stacked.map((p) => Math.max(0, p - over));
}

@Component({
  selector: 'sb-r-ruler',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './r-ruler.component.scss',
  template: `
    @if (geometry(); as g) {
      <div class="track" role="img" [attr.aria-label]="ariaLabel()">
        @for (t of g.ticks; track t.r) { <span class="tick" [style.left.%]="t.pct"></span> }
        @if (g.dot; as d) { <span class="dot" [class.overflow]="d.overflow !== null" [style.left.%]="d.pct"></span> }
      </div>
      <div class="labels" aria-hidden="true">
        @for (t of g.ticks; track t.r; let i = $index) {
          <span class="label" [style.left.%]="lefts()[i]">{{ t.label }}</span>
        }
        @if (g.dot; as d) {
          <span class="dot-label" [class.low]="d.overflow === 'low'" [class.high]="d.overflow === 'high'"
                [style.left.%]="d.pct">{{ d.label }}</span>
        }
      </div>
    }
  `,
})
export class RRuler {
  readonly geometry = input<RulerGeometry | null>(null);

  protected readonly lefts = computed(() => labelLefts(this.geometry()?.ticks.map((t) => t.pct) ?? []));
  protected readonly ariaLabel = computed(() => {
    const g = this.geometry();
    if (!g) return null;
    const span = `R progress from ${g.ticks[0].label} to ${g.ticks[g.ticks.length - 1].label}`;
    return g.dot ? `${span}, at ${rLabel(g.dot.r)}` : span;
  });
}
```

Create `frontend/src/app/ui/chart/r-ruler.component.scss`:

```scss
@use 'sb' as *;

:host { display: block; padding: var(--space-4) var(--space-8) 0; }

.track {
  position: relative;
  height: 14px;
  border-radius: var(--radius-sm);
  background: var(--surface-raised);
  border: 1px solid var(--border);
}

.tick {
  position: absolute;
  top: 2px;
  bottom: 2px;
  width: 1px;
  background: var(--text-muted);
}

.dot {
  position: absolute;
  top: 50%;
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: var(--accent);
  transform: translate(-50%, -50%);

  &.overflow { background: var(--warn); }
}

.labels {
  position: relative;
  height: calc(var(--text-micro) * 2.6);
  font-size: var(--text-micro);
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.label, .dot-label {
  position: absolute;
  top: 0;
  transform: translateX(-50%);
}

.dot-label {
  top: calc(var(--text-micro) * 1.3);
  color: var(--text);

  &.low { transform: none; }
  &.high { transform: translateX(-100%); }
}

@include phone {
  :host { padding-inline: var(--space-4); }
}
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/r-ruler.spec.ts --include src/app/ui/chart/excursion-boxes.spec.ts --include src/app/ui/chart/fill-markers.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/chart/primitives/box-primitive.ts frontend/src/app/ui/chart/primitives/box-primitive.spec.ts \
  frontend/src/app/ui/chart/excursion-boxes.ts frontend/src/app/ui/chart/excursion-boxes.spec.ts
git commit -m "feat(ui): dashed MFE/MAE boxes from stored excursion prices, closed trades only (V255-7)"
git add frontend/src/app/ui/chart/r-ruler.ts frontend/src/app/ui/chart/r-ruler.component.scss frontend/src/app/ui/chart/r-ruler.spec.ts
git commit -m "feat(ui): R-progress ruler from the original stop to the last target (V255-7)"
```

