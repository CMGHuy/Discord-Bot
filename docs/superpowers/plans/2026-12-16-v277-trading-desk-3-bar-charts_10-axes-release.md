# v277 — Trading desk, release 3, part 10: equity controls on the toolbar, chart axes and units, docs, release check

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§3.3, "Testing and acceptance", "Risks", and "Brief-time corrections, release 3", items 3, 14 and 15)
**Index:** [2026-12-16-v277-trading-desk-3-bar-charts_0-index.md](2026-12-16-v277-trading-desk-3-bar-charts_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff bind every task here.

Tasks V277-71b, V277-72, V277-72c, V277-72b, V277-73, V277-74. They do not run back to back: the index's waves put V277-71b (after V277-71 and V277-70b) and V277-72 then V277-72c in wave 6, V277-72b in wave 7, V277-73 in wave 13 and V277-74 last. V277-71b moves the Dashboard equity chart's two controls onto the shared toolbar. V277-72, V277-72c and V277-72b give the SVG and HTML charts axes, tick labels and a named unit, drawn at the width they have on screen. Correction 15 exempts sparklines, donut, gauge, bar list, heatmap and exposure strip, because they label their values directly. V277-73 brings the docs and the Codex mirror up to the release. V277-74 is the release check, run by the controller.

Commands run from the worktree root. The narrow frontend run is
`node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include <spec path relative to frontend/>` (several `--include`s allowed). Never `cd frontend`; never the full suite. Releases 1 and 2 and earlier parts edited several of the files below: find code by selector or symbol, never by a line number, and keep every edit those tasks made that this task does not name.

# Phase 43: one chart toolbar at every call site

### Task V277-71b: The equity chart's Interval and Trades counted on the toolbar

**Model:** sonnet — a projection slot in a shared component plus a layout move whose baseline alignment three widths depend on.

Correction 3: `sb-equity-candles` puts its Interval control and its "Trades counted" control on `sb-chart-toolbar`, both still `sb-segmented`. The two captioned `sb-field`s inside `div.controls` move as one block, so the phone wrap, the bottom-edge alignment and `v246-bar-alignment-check.mjs` (which measures `sb-equity-candles .controls`) stay as they are. The equity chart has no fullscreen today and gets none here, so the toolbar learns to leave its Fullscreen button out.

**Files:**
- Modify: `frontend/src/app/ui/chart/chart-toolbar.ts`, `frontend/src/app/ui/chart/chart-toolbar.spec.ts`
- Modify: `frontend/src/app/workspaces/dashboard/panels/equity-candles.ts`, `equity-candles.component.scss`, `equity-candles.spec.ts` (same folder)

**Interfaces:**
- Consumes: V277-71's `sb-chart-toolbar` (ranges as `sb-segmented.range`, layer toggles `button[sb-button].layer-toggle`, Fullscreen a `button` with `aria-label="Fullscreen"`, all inside the element with `role="toolbar"`); V277-70b's `EquityCandles`, whose series code this task does not touch.
- Produces: `<ng-content select="[chart-controls]" />` as the first content of the toolbar element; `ChartToolbar.showFullscreen = input(true)`; `sb-equity-candles` renders `sb-chart-toolbar.toolbar` with `div.controls[chart-controls]`.

- [ ] **Step 1: Write the failing toolbar tests**

In `chart-toolbar.spec.ts` add `Component` to the `@angular/core` import and append:

```ts
@Component({
  imports: [ChartToolbar],
  template: `<sb-chart-toolbar [showFullscreen]="false"><div chart-controls class="own">Interval</div></sb-chart-toolbar>`,
})
class OwnControls {}

describe('sb-chart-toolbar with the chart\'s own controls (v277 correction 3)', () => {
  it('puts them first on the bar and leaves Fullscreen out when the chart has none', () => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        { provide: ViewportService, useValue: viewportStub('lg', { finePointer: true }) },
        { provide: CHART_PREFS_STORE, useValue: new Map<string, string>() },
      ],
    });
    const fixture = TestBed.createComponent(OwnControls);
    fixture.detectChanges();
    const bar = (fixture.nativeElement as HTMLElement).querySelector('[role="toolbar"]')!;
    expect(bar.firstElementChild!.className).toBe('own');
    expect(bar.querySelector('button')).toBeNull();
  });

  it('keeps Fullscreen by default', () => {
    expect(mount('lg', {}).el.querySelector('button[aria-label="Fullscreen"]')).not.toBeNull();
  });
});
```

- [ ] **Step 2: Write the failing equity tests**

In `equity-candles.spec.ts`:

1. `'puts the readout on the toggle buttons' text line on desktop …'` expects `ruleBody(sourceCss, '.toolbar, .readout')` to be `'align-self: last baseline;'`.
2. In `'wraps both segmented groups of the toggle row in a field'` the slice starts at `SOURCE.indexOf('<div chart-controls class="controls">')` and still ends at `SOURCE.indexOf('@if (readout().length)')`.
3. In `describe('sb-equity-candles toggles in sb-field (v246 §A2)')` add:

```ts
  it('sits on the shared chart toolbar, with no Fullscreen button (v277 correction 3)', () => {
    const { el } = render(response(MIXED));
    const bar = el.querySelector('sb-chart-toolbar.toolbar [role="toolbar"]')!;
    expect(bar.getAttribute('aria-label')).toBe('Chart controls');
    expect([...bar.children].map((c) => c.className)).toEqual(['controls']);
    expect([...bar.querySelectorAll('sb-segmented')].map((s) => s.classList[0])).toEqual(['timeframe', 'basis']);
    expect(bar.querySelector('button[aria-label="Fullscreen"]')).toBeNull();
  });

  it('gives the controls the whole bar, so they wrap on a phone instead of scrolling', () => {
    expect(SOURCE_CSS).toMatch(/\.controls\s*\{[^}]*flex:\s*1 1 auto;[^}]*flex-wrap:\s*wrap;/);
    expect(ruleBody(SOURCE_CSS, '.toolbar')).toContain('grid-area: controls;');
  });
```

- [ ] **Step 3: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/chart/chart-toolbar.spec.ts --include src/app/workspaces/dashboard/panels/equity-candles.spec.ts`
Expected: FAIL — `showFullscreen` is not a known property of `sb-chart-toolbar`; no `sb-chart-toolbar` inside `sb-equity-candles`.

- [ ] **Step 4: The toolbar**

In `chart-toolbar.ts`, directly inside the element with `role="toolbar"`, before the ranges block:

```html
      <!-- A chart's own controls (the equity chart's Interval and Trades), before everything shared. -->
      <ng-content select="[chart-controls]" />
```

Wrap the Fullscreen button in `@if (showFullscreen()) { … }`, its markup unchanged, and add to the class:

```ts
  /** False for a chart with no fullscreen view (the Dashboard's equity chart). */
  readonly showFullscreen = input(true);
```

- [ ] **Step 5: The equity chart**

In `equity-candles.ts` import `ChartToolbar` from `'../../../ui/chart/chart-toolbar'` and add it to `imports`. The controls block becomes (both `sb-field`s and their `sb-segmented`s move in unchanged):

```html
    <sb-chart-toolbar class="toolbar" [showFullscreen]="false">
      <div chart-controls class="controls">
        <sb-field label="Interval" size="auto" [fullRow]="true">
          <sb-segmented
            class="timeframe"
            label="Candle interval"
            [options]="timeframeOptions"
            [value]="store.tf()"
            (valueChange)="onTimeframe($event)"
          />
        </sb-field>
        <sb-field label="Trades" size="auto" [fullRow]="true">
          <sb-segmented
            class="basis"
            label="Trades counted"
            [options]="basisOptions"
            [value]="store.basis()"
            (valueChange)="onBasis($event)"
          />
        </sb-field>
      </div>
    </sb-chart-toolbar>
```

In `equity-candles.component.scss` the grid area moves from the controls to the toolbar:

```scss
.toolbar {
  grid-area: controls;
  min-width: 0;
}
/* v246 §A2: the bottom edge, not the centre: both toggles sit in
   captioned sb-fields, so their field bottoms are the button bottoms.
   The block fills the toolbar, so on a phone each field takes its own row. */
.controls {
  flex: 1 1 auto;
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: var(--space-6) var(--space-10);
  min-width: 0;
}
```

In the `desktop-up` block the selector `.controls, .readout` becomes `.toolbar, .readout`, body unchanged.

- [ ] **Step 6: Run the tests and the gates**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/chart/chart-toolbar.spec.ts --include src/app/workspaces/dashboard/panels/equity-candles.spec.ts --include src/app/workspaces/dashboard/panels/portfolio-value.spec.ts --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/hit-area.spec.ts --include src/app/ui/layout.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 7: Look at it at three widths**

Against a local instance of this branch's build: `node frontend/scripts/browse.mjs shots --out logs/v277-r3/71b --path /dashboard --widths 390,768,1024 --clip "sb-equity-candles"`
Expected: at 390 Interval and Trades each on their own row, nothing scrolling sideways; at 768 both on one row; at 1024 the readout's text on the same line as the buttons' text. Then `node frontend/scripts/v246-bar-alignment-check.mjs --base http://localhost:1234`; its `dashboard` lines pass.

- [ ] **Step 8: Commit**

`git grep -nP "\x08" -- frontend/src frontend/scripts` prints nothing first.

```bash
git add frontend/src/app/ui/chart/chart-toolbar.ts frontend/src/app/ui/chart/chart-toolbar.spec.ts \
  frontend/src/app/workspaces/dashboard/panels/equity-candles.ts \
  frontend/src/app/workspaces/dashboard/panels/equity-candles.component.scss \
  frontend/src/app/workspaces/dashboard/panels/equity-candles.spec.ts
git commit -m "feat(ui): the equity chart's interval and trades controls sit on the shared chart toolbar (V277-71b)"
```

# Phase 44: charts draw axes and name their unit

### Task V277-72: Axis helpers, and the exposure strip's side insets

**Model:** sonnet — tick maths with edge cases that every following axis rests on.

The first half of correction 15's axis work: the pure helpers V277-72c and V277-72b draw with, and the insets that keep the Benchmark tab's exposure strip under its chart once the chart gets a label column. The strip itself stays exempt from axes. Nothing looks different after this task.

**Files:**
- Create: `frontend/src/app/ui/chart/svg-axis.ts`, `frontend/src/app/ui/chart/svg-axis.spec.ts`
- Modify: `frontend/src/app/ui/exposure-strip.ts`, `frontend/src/app/ui/exposure-strip.spec.ts`

**Interfaces:**
- Consumes: `tokenPx`, `CHART_CHROME` (`ui/chart/chart-frame.ts`), `TICK_FALLBACK_PX` (`ui/chart/chart-theme.ts`), `num` (`ui/format.ts`).
- Produces, in `ui/chart/svg-axis.ts`, for V277-72c and V277-72b: `lineChartTicks(min: number, max: number, count?: number): number[]`; `tickLabels(ticks: readonly number[]): string[]`; `axisGutter(labels: readonly string[]): number`; `TICK_GAP_X = 84`. Also `ExposureStrip.inset = input<{ left: number; right: number }>({ left: 0, right: 0 })`.

- [ ] **Step 1: Write the failing axis tests** in `frontend/src/app/ui/chart/svg-axis.spec.ts`

```ts
import { describe, expect, it } from 'vitest';

import { TICK_GAP_X, axisGutter, lineChartTicks, tickLabels } from './svg-axis';

describe('lineChartTicks (v277 §3.3)', () => {
  it.each([
    { min: 0, max: 100, count: 4, ticks: [0, 50, 100] },
    { min: 0, max: 0.3, count: 3, ticks: [0, 0.1, 0.2, 0.3] },
    { min: -0.4, max: 1.1, count: 4, ticks: [0, 0.5, 1] },
    { min: 0, max: 37, count: 5, ticks: [0, 10, 20, 30] },
  ])('gives round values inside $min..$max', ({ min, max, count, ticks }) => {
    expect(lineChartTicks(min, max, count)).toEqual(ticks);
  });

  it('never packs more than count steps in, so a caller can size count from its width', () => {
    for (const [min, max] of [[0, 7], [-3.3, 9.1], [12, 13], [0, 0.0042]]) {
      const ticks = lineChartTicks(min, max, 3);
      for (let i = 1; i < ticks.length; i += 1) expect(ticks[i] - ticks[i - 1]).toBeGreaterThanOrEqual((max - min) / 3 - 1e-9);
    }
  });

  it('falls back to the two ends when fewer than two round values fit', () => {
    expect(lineChartTicks(6, 9, 1)).toEqual([6, 9]);
  });

  it('gives a flat range its one value, and an empty one none', () => {
    expect(lineChartTicks(5, 5)).toEqual([5]);
    expect(lineChartTicks(Infinity, -Infinity)).toEqual([]);
  });
});

describe('tickLabels and axisGutter', () => {
  it('prints every tick with the decimals the finest one needs, and a true minus', () => {
    expect(tickLabels([0, 0.5, 1])).toEqual(['0.0', '0.5', '1.0']);
    expect(tickLabels([-10, 0, 1000])).toEqual(['−10', '0', '1,000']);
    expect(tickLabels([])).toEqual([]);
  });

  it('is wide enough for the longest label in the mono face at the text floor', () => {
    expect(axisGutter(['0', '−12.50%'])).toBeGreaterThanOrEqual(7 * 12.5 * 0.6);
    expect(axisGutter([])).toBe(8);
    expect(TICK_GAP_X).toBe(84);
  });
});
```

In `exposure-strip.spec.ts`, `describe('ExposureStrip')`, add:

```ts
  it('keeps the side room its chart\'s axis takes, and none by default', () => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const fixture = TestBed.createComponent(ExposureStrip);
    fixture.componentRef.setInput('dates', DATES);
    fixture.componentRef.setInput('bars', []);
    fixture.detectChanges();
    const host = fixture.nativeElement as HTMLElement;
    expect([host.style.paddingLeft, host.style.paddingRight]).toEqual(['0px', '0px']);
    fixture.componentRef.setInput('inset', { left: 48, right: 8 });
    fixture.detectChanges();
    expect([host.style.paddingLeft, host.style.paddingRight]).toEqual(['48px', '8px']);
  });
```

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/chart/svg-axis.spec.ts --include src/app/ui/exposure-strip.spec.ts`
Expected: FAIL — `./svg-axis` cannot be resolved; `inset` is not an input of `ExposureStrip`.

- [ ] **Step 3: The axis helpers** `frontend/src/app/ui/chart/svg-axis.ts`

```ts
import { num } from '../format';
import { CHART_CHROME, tokenPx } from './chart-frame';
import { TICK_FALLBACK_PX } from './chart-theme';

/** Least px between two labelled x ticks: a six-character figure at the 125% text step, with air. */
export const TICK_GAP_X = 84;

/** One digit of the mono face, in em (SB Desk Mono, 600 of 1000 units). */
const MONO_ADVANCE = 0.6;
const GUTTER_AIR = 8;

/**
 * Round values (1, 2 or 5 times a power of ten apart) inside [min, max], at
 * most `count` steps over the span, so two ticks are never nearer than
 * span/count. Fewer than two such values: the two ends, so an axis always
 * shows a scale. One value for a flat range, none for an empty one.
 */
export function lineChartTicks(min: number, max: number, count = 4): number[] {
  const span = max - min;
  if (!Number.isFinite(span)) return [];
  if (span <= 0) return [min];
  const raw = span / Math.max(1, count);
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = power * ([1, 2, 5, 10].find((m) => m * power >= raw * (1 - 1e-9)) ?? 10);
  const first = Math.ceil(min / step - 1e-9);
  const last = Math.floor(max / step + 1e-9);
  const ticks = Array.from({ length: Math.max(0, last - first + 1) }, (_, i) =>
    Number(((first + i) * step).toPrecision(12)));
  return ticks.length >= 2 ? ticks : [min, max];
}

/** The ticks as plain figures, all with the decimals the finest one needs (two at most). */
export function tickLabels(ticks: readonly number[]): string[] {
  const exact = (d: number) => ticks.every((t) => Math.abs(Number(t.toFixed(d)) - t) < 1e-9);
  const decimals = [0, 1, 2].find(exact) ?? 2;
  return ticks.map((t) => num(t, decimals));
}

/** Width of a y axis's label column: its longest label at the live tick size, plus air. */
export function axisGutter(labels: readonly string[]): number {
  const longest = Math.max(0, ...labels.map((label) => label.length));
  return Math.ceil(longest * tokenPx(CHART_CHROME.tickSize, TICK_FALLBACK_PX) * MONO_ADVANCE) + GUTTER_AIR;
}
```

- [ ] **Step 4: The strip's insets**

In `exposure-strip.ts`:

```ts
  // in @Component
  host: { '[style.padding-left.px]': 'inset().left', '[style.padding-right.px]': 'inset().right' },
  // in the class
  /** The px the chart above keeps for its axis, so a bar stays under its day. */
  readonly inset = input<{ left: number; right: number }>({ left: 0, right: 0 });
```

- [ ] **Step 5: Run the tests**

Run the Step 2 command.
Expected: PASS, 0 failed.

- [ ] **Step 6: Commit**

`git grep -nP "\x08" -- frontend/src frontend/scripts` prints nothing first.

```bash
git add frontend/src/app/ui/chart/svg-axis.ts frontend/src/app/ui/chart/svg-axis.spec.ts \
  frontend/src/app/ui/exposure-strip.ts frontend/src/app/ui/exposure-strip.spec.ts
git commit -m "feat(ui): round axis ticks, label gutters and the exposure strip's side insets (V277-72)"
```

### Task V277-72c: `sb-line-chart` draws axes and names its unit

**Model:** sonnet — a chart redrawn at its measured width, and seven call sites that must name a unit in the same commit.

Split from V277-72 for the 20 KB cap; run it directly after V277-72 and before V277-72b (both edit `gallery.ts`). Correction 15: `sb-line-chart` draws its axis labels and unit at its measured width, never as stretched SVG text. Today its 600×220 viewBox is stretched to the box and it has no axes at all. Two things that lean on the old edge-to-edge drawing change with it. The Benchmark tab's exposure strip shares the chart's dates, so it takes the chart's side insets (V277-72) and its bars stay under their days. Small multiples get panes at least 240px wide, the width `chartWidth` never goes under, so tick text is not scaled down.

Two defects surface with the axis and are fixed here. `referenceLine` 0 was never drawn, because `@if (referenceLine(); as ref)` treats 0 as absent. Hover picked a date by its index while points are placed by time, so on uneven dates the tooltip would contradict the date axis.

**Files:**
- Modify: `frontend/src/app/ui/line-chart.ts`, `line-chart.component.scss`, `line-chart.spec.ts`; `small-multiples.ts`, `small-multiples.component.scss`, `small-multiples.spec.ts` (all in `frontend/src/app/ui/`)
- Modify: `frontend/src/app/workspaces/analytics/tabs/benchmark.ts` + `.spec.ts`, `edge.ts` + `.spec.ts`, `partials.ts`; `frontend/src/app/workspaces/gallery/gallery.ts`

**Interfaces:**
- Consumes: V277-72's `lineChartTicks`, `axisGutter` (`ui/chart/svg-axis.ts`) and `ExposureStrip.inset`; `chartWidth(host, fallback)` (`ui/chart/chart-width.ts`); `date` (`ui/format.ts`).
- Produces: `LineChart.unit = input.required<string>()`, `LineChart.plotInset: Signal<{ left: number; right: number }>`, `SmallMultiples.unit = input.required<string>()`.

- [ ] **Step 1: Write the failing tests**

`line-chart.spec.ts`: `unit` is required, so all three `render` helpers and the `on` fixture of the `zeroLine` test call `setInput('unit', 'Return (%)')` before `detectChanges()`. Append:

```ts
describe('LineChart axes (v277 §3.3, correction 15)', () => {
  const at = (date: string, value: number) => ({ date, value });
  function render(points: { date: string; value: number }[], inputs: Record<string, unknown> = {}) {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const fixture = TestBed.createComponent(LineChart);
    fixture.componentRef.setInput('series', [{ name: 'a', points }]);
    fixture.componentRef.setInput('unit', 'ExpR (R)');
    for (const [name, value] of Object.entries(inputs)) fixture.componentRef.setInput(name, value);
    fixture.detectChanges();
    return { fixture, el: fixture.nativeElement as HTMLElement };
  }
  const texts = (el: HTMLElement, selector: string) => [...el.querySelectorAll(selector)].map((t) => t.textContent!.trim());
  const SPAN = [at('2026-01-01', -1), at('2026-01-03', 2), at('2026-01-21', 1)];

  it('names its unit, labels round values in the caller\'s format, and dates both ends', () => {
    const { el } = render(SPAN, { valueFormat: (v: number) => `${v}R` });
    expect(texts(el, 'text.unit')).toEqual(['ExpR (R)']);
    expect(texts(el, 'text.tick.y')).toEqual(['-1R', '0R', '1R', '2R']);
    const dates = texts(el, 'text.tick.x');
    expect([dates[0], dates.at(-1)]).toEqual([date('2026-01-01'), date('2026-01-21')]);
    expect(el.querySelector('svg')!.getAttribute('aria-label')).toBe('ExpR (R) over time');
    expect(el.querySelectorAll('line.axis')).toHaveLength(2);
  });

  it('draws every point inside the axes', () => {
    const { fixture, el } = render(SPAN);
    const { left, right } = fixture.componentInstance.plotInset();
    const xs = [...el.querySelector('path.series')!.getAttribute('d')!.matchAll(/[ML] ([\d.]+) /g)].map((m) => Number(m[1]));
    expect(xs[0]).toBeCloseTo(left, 1);
    expect(xs.at(-1)).toBeCloseTo(600 - right, 1);
  });

  it('draws at its box\'s own width, so tick text is never stretched or shrunk', async () => {
    const original = Object.getOwnPropertyDescriptor(Element.prototype, 'clientWidth')!;
    Object.defineProperty(Element.prototype, 'clientWidth', {
      configurable: true, get() { return (this as HTMLElement).classList.contains('plot') ? 291 : 0; },
    });
    try {
      const { fixture, el } = render(SPAN);
      await fixture.whenStable();
      fixture.detectChanges();
      const svg = el.querySelector('svg')!;
      expect(svg.getAttribute('viewBox')).toBe(`0 0 291 ${svg.getAttribute('height')}`);
      expect(svg.hasAttribute('preserveAspectRatio')).toBe(false);
    } finally {
      Object.defineProperty(Element.prototype, 'clientWidth', original);
    }
  });

  it('draws a reference line at 0, and none for a value outside the axis', () => {
    expect(render(SPAN, { referenceLine: 0 }).el.querySelector('line.reference')).not.toBeNull();
    expect(render(SPAN, { referenceLine: 55 }).el.querySelector('line.reference')).toBeNull();
    expect(render([at('2026-01-01', 1), at('2026-01-02', 2)], { zeroLine: true }).el.querySelector('line.zero')).toBeNull();
  });

  it('one date gets one label, a flat series one value', () => {
    const { el } = render([at('2026-01-01', 5)]);
    expect(texts(el, 'text.tick.x')).toEqual([date('2026-01-01')]);
    expect(texts(el, 'text.tick.y')).toEqual(['5.00']);
  });

  it('hovers the date nearest in time, the one the axis shows under the pointer', () => {
    const { fixture, el } = render(SPAN);
    const svg = el.querySelector('svg')!;
    svg.getBoundingClientRect = () => ({ left: 0, width: 600 }) as DOMRect;
    const { left, right } = fixture.componentInstance.plotInset();
    // 70% of the way is 15 January: nearer the 21st than the 3rd.
    svg.dispatchEvent(new MouseEvent('pointermove', { clientX: left + 0.7 * (600 - left - right), bubbles: true }));
    fixture.detectChanges();
    expect(el.querySelector('.tooltip strong')!.textContent).toBe('2026-01-21');
  });

  it('writes figures in the numeric face at the text floor', () => {
    const css = componentCss('app/ui/line-chart.ts');
    expect(ruleBody(css, '.tick')).toContain('font-family: var(--font-num); font-variant-numeric: tabular-nums;');
    expect(ruleBody(css, '.unit, .tick')).toContain(`font-size: var(${SVG_CHART_TOKENS.labelSize});`);
  });
});
```

Import `date` from `'./format'`. In `small-multiples.spec.ts` set `unit` to `'Cumulative R'` in the existing test and add there: both panes' `text.unit` read `Cumulative R`, and `ruleBody(componentCss('app/ui/small-multiples.ts'), '.grid')` contains `minmax(min(240px, 100%), 1fr)`. In `benchmark.spec.ts`, beside the assertion that finds `.chart sb-exposure-strip`: `el.querySelector('.chart text.unit')!.textContent` is `'Cumulative return (%)'`, and the strip's `style.paddingLeft` is not `'0px'`. In `edge.spec.ts`, in `'shows scoped rolling measures and all-time calibration'`: the `sb-line-chart text.unit` texts equal `['Trades won (%)', 'ExpR (R)', 'Cumulative R']`.

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/line-chart.spec.ts --include src/app/ui/small-multiples.spec.ts`
Expected: FAIL — `unit` is not an input of `LineChart`.

- [ ] **Step 3: The line chart**

In `line-chart.ts` add `ElementRef`, `viewChild` to the core import, `date` to the `./format` import, and import `chartWidth` and `lineChartTicks` and `axisGutter`. Above the component:

```ts
/** First-paint width (and jsdom's); the drawing then takes its box's own width. */
const FALLBACK_W = 600;
const H = 172, TOP = 20, BOTTOM = 22, RIGHT = 8;
/** From this plot width a third date fits between the two ends. */
const MID_DATE_MIN_W = 360;

/** The dates the x axis names: both ends, and the one nearest the middle where it fits clear of them. */
function axisDates(dates: readonly string[], xScale: (date: string) => number, plotWidth: number): string[] {
  if (dates.length < 2) return [...dates];
  const ends = [dates[0], dates[dates.length - 1]];
  if (plotWidth < MID_DATE_MIN_W) return ends;
  const off = (d: string) => Math.abs(xScale(d) - 0.5);
  const mid = dates.reduce((best, d) => (off(d) < off(best) ? d : best));
  return off(mid) <= 0.15 ? [ends[0], mid, ends[1]] : ends;
}
```

The `<svg>` and its lines become the following; tooltip, legend and the empty state stay as they are, after `</div>`:

```html
      <div class="plot" #plot>
      <svg [attr.viewBox]="'0 0 ' + w() + ' ' + h" width="100%" [attr.height]="h" role="img"
           [attr.aria-label]="unit() + ' over time'"
           (pointermove)="onPointerMove($event)" (pointerdown)="onPointerMove($event)" (pointerleave)="onPointerLeave($event)">
        <text class="unit" x="0" y="12">{{ unit() }}</text>
        @for (t of yTicks(); track t.value) {
          <line class="grid" [attr.x1]="left()" [attr.x2]="w() - right" [attr.y1]="t.y" [attr.y2]="t.y" />
          <text class="tick y" [attr.x]="left() - 6" [attr.y]="t.y + 4" text-anchor="end">{{ t.label }}</text>
        }
        <line class="axis" [attr.x1]="left()" [attr.x2]="left()" [attr.y1]="top" [attr.y2]="h - bottom" />
        <line class="axis" [attr.x1]="left()" [attr.x2]="w() - right" [attr.y1]="h - bottom" [attr.y2]="h - bottom" />
        @for (t of xTicks(); track t.date) {
          <text class="tick x" [attr.x]="t.x" [attr.y]="h - 6" [attr.text-anchor]="t.anchor">{{ t.label }}</text>
        }
        @if (referenceY(); as y) {
          <line class="reference" [attr.x1]="left()" [attr.x2]="w() - right" [attr.y1]="y" [attr.y2]="y" />
        }
        @if (zeroY(); as y) {
          <line class="zero" [attr.x1]="left()" [attr.x2]="w() - right" [attr.y1]="y" [attr.y2]="y" />
        }
        @for (series of series(); track series.name; let i = $index) {
          <path class="series" [attr.d]="pathFor(series)"
                [attr.stroke]="colorOf(series, i)" [attr.stroke-dasharray]="series.dashed ? '6 4' : null" fill="none" />
        }
      </svg>
      </div>
```

(A drawn y is never 0: the plot starts at `TOP`, so `; as y` is safe here.) In the class, `unit` joins the inputs; `pathFor`, `refY`, `nearestDates` and `onPointerMove` are replaced:

```ts
  /** What the y axis counts, in words: "ExpR (R)", "Trades won (%)". */
  readonly unit = input.required<string>();

  private readonly plot = viewChild<ElementRef<HTMLElement>>('plot');
  protected readonly w = chartWidth(() => this.plot()?.nativeElement, FALLBACK_W);
  protected readonly h = H;
  protected readonly top = TOP;
  protected readonly bottom = BOTTOM;
  protected readonly right = RIGHT;

  private readonly domain = computed(() =>
    this.yDomain() ?? { min: Math.min(...this.allValues()), max: Math.max(...this.allValues()) });
  protected readonly yTicks = computed(() =>
    lineChartTicks(this.domain().min, this.domain().max).map((value) => ({ value, y: this.y(value), label: this.valueFormat()(value) })));
  protected readonly left = computed(() => axisGutter(this.yTicks().map((t) => t.label)));
  /** The px each side of the plot, for a strip that shares its dates (`sb-exposure-strip`). */
  readonly plotInset = computed(() => ({ left: this.left(), right: RIGHT }));

  private readonly sortedDates = computed(() =>
    [...new Set(this.allDates())].sort((a, b) => new Date(a).getTime() - new Date(b).getTime()));
  protected readonly xTicks = computed(() => {
    const dates = axisDates(this.sortedDates(), this.xScale(), this.w() - this.left() - RIGHT);
    return dates.map((d, i) => ({
      date: d, label: date(d), x: this.x(this.xScale()(d)),
      anchor: i === 0 ? 'start' : i === dates.length - 1 ? 'end' : 'middle',
    }));
  });

  protected readonly referenceY = computed(() => this.lineY(this.referenceLine()));
  protected readonly zeroY = computed(() => this.lineY(this.zeroLine() ? 0 : null));

  private x(fraction: number): number {
    return this.left() + fraction * (this.w() - this.left() - RIGHT);
  }
  private y(value: number): number {
    return TOP + (1 - this.yScale()(value)) * (H - TOP - BOTTOM);
  }
  /** A fixed line's height, or null when the axis does not reach its value. */
  private lineY(value: number | null): number | null {
    const { min, max } = this.domain();
    return value === null || value < min || value > max ? null : this.y(value);
  }

  protected pathFor(series: LineChartSeries): string {
    const plotHeight = H - TOP - BOTTOM;
    return seriesPath(series, this.xScale(), this.yScale()).replace(/([ML]) ([\d.]+) ([\d.]+)/g, (_, cmd, x, y) =>
      `${cmd} ${this.x(Number(x)).toFixed(2)} ${(TOP + Number(y) * plotHeight).toFixed(2)}`);
  }

  protected onPointerMove(event: PointerEvent): void {
    const dates = this.sortedDates();
    if (dates.length === 0) return;
    const rect = (event.currentTarget as SVGSVGElement).getBoundingClientRect();
    const plotWidth = rect.width - this.left() - RIGHT;
    const fraction = rect.width > 0 ? (event.clientX - rect.left - this.left()) / plotWidth : 0;
    const off = (d: string) => Math.abs(this.xScale()(d) - fraction);
    this.hoverIndex.set(dates.reduce((best, d, i) => (off(d) < off(dates[best]) ? i : best), 0));
  }
```

`tooltipDate` reads `sortedDates()`. The comment above `onPointerMove` about jsdom stays. In `line-chart.component.scss` delete the `svg` rule's `height` and `width` (the attributes set them), give `svg` `display: block`, and add:

```scss
line.grid {
  stroke: var(--border);
  stroke-width: var(--chart-stroke-thin);
}
line.axis {
  stroke: var(--border-strong);
  stroke-width: var(--chart-stroke-thin);
}
.unit,
.tick {
  fill: var(--text-secondary);
  font-size: var(--text-micro);
}
.tick {
  font-family: var(--font-num);
  font-variant-numeric: tabular-nums;
}
```

- [ ] **Step 4: Small multiples and the callers**

`small-multiples.ts`: `readonly unit = input.required<string>();`, passed as `[unit]="unit()"`. Its stylesheet: `.grid` uses `repeat(auto-fill, minmax(min(240px, 100%), 1fr))`, and `sb-line-chart` loses `height: 96px` (the chart sets its own height; the old rule let it overflow its pane).

| Call site | Change |
|---|---|
| `benchmark.ts` | `<sb-line-chart #returnChart unit="Cumulative return (%)" …>`; `<sb-exposure-strip [inset]="returnChart.plotInset()" …>` |
| `edge.ts` Rolling win rate | `unit="Trades won (%)"` |
| `edge.ts` Rolling ExpR | `unit="ExpR (R)"` |
| `edge.ts` Strategy cumulative R | `unit="Cumulative R"` on `sb-small-multiples` |
| `partials.ts` month trend | `unit="Runner beat all-out (%)"` |
| `gallery.ts` two `sb-line-chart` | `unit="Sample value"`; the panel heading "Line chart (tooltip only)" becomes "Line chart (axes, unit and tooltip)" |
| `gallery.ts` `sb-small-multiples` | `unit="Cumulative R"` |

The gallery paragraph above those panels says "Only the trade chart draws all four."; it becomes "The trade chart and the line chart draw all four."

- [ ] **Step 5: Run the tests and the gates**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/line-chart.spec.ts --include src/app/ui/small-multiples.spec.ts --include src/app/ui/exposure-strip.spec.ts --include src/app/workspaces/analytics/tabs/benchmark.spec.ts --include src/app/workspaces/analytics/tabs/edge.spec.ts --include src/app/workspaces/analytics/tabs/partials.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/ui/svg-colour.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/text-styles.spec.ts`
Expected: PASS, 0 failed. A shape test elsewhere that names the old `preserveAspectRatio` or 600×220 box is updated here.

- [ ] **Step 6: Commit**

`git grep -nP "\x08" -- frontend/src frontend/scripts` prints nothing first.

```bash
git add frontend/src/app/ui frontend/src/app/workspaces/analytics/tabs frontend/src/app/workspaces/gallery/gallery.ts
git commit -m "feat(ui): the line chart draws its axes at its own width and names its unit (V277-72c)"
```

### Task V277-72b: Histogram, scatter, dot plot, strip plot and waterfall draw axes and units

**Model:** sonnet — five small charts, two of them redrawn at their measured width, and every call site that must pass a unit.

Correction 15: the histogram draws axes, and none of these five is on the exempt list. The histogram's bins are already its one axis; it gains the count axis (0, the full-width value, and what is counted between them). The strip plot and the waterfall gain a row of ticks under the plot, with the unit in their label column. The scatter and the dot plot are redrawn at their box's width (`chartWidth`), because a scaled viewBox would scale their tick text.

**Files:**
- Modify: `frontend/src/app/ui/histogram.ts`, `histogram.component.scss`, `histogram.spec.ts`; `scatter.ts`, `scatter.component.scss`; `dot-plot.ts`, `dot-plot.component.scss`, `dot-plot.spec.ts`; `strip-plot.ts`, `strip-plot.component.scss`, `strip-plot.spec.ts`; `waterfall.ts`, `waterfall.component.scss`, `waterfall.spec.ts` (all in `frontend/src/app/ui/`)
- Create: `frontend/src/app/ui/scatter.spec.ts`
- Modify: `frontend/src/app/workspaces/analytics/tabs/attribution.ts`, `edge.ts`, `execution.ts`, `overview.ts`, `partials.ts`, `pipeline.ts`, `attribution.spec.ts`, `execution.spec.ts`, `partials.spec.ts` (all in `frontend/src/app/workspaces/analytics/tabs/`); `frontend/src/app/workspaces/gallery/gallery.ts`

**Interfaces:**
- Consumes: V277-72's `lineChartTicks`, `tickLabels`, `axisGutter`, `TICK_GAP_X` (`ui/chart/svg-axis.ts`); `chartWidth` (`ui/chart/chart-width.ts`).
- Produces: `unit = input.required<string>()` on `Histogram`, `StripPlot` and `Waterfall`: the words drawn on the axis. `StripPlot`'s old `unit` suffix ("d", " sessions") is renamed `suffix`, default `'d'`. `ScatterComponent.xLabel` and `yLabel` become `input.required<string>()`. `DotPlot` keeps `yLabel` as its worded unit; its x axis is always trades.

- [ ] **Step 1: Write the failing tests**

`histogram.spec.ts`: `mount`, `render` and the own-predicate test set `unit` to `'trades'`. Append:

```ts
describe('Histogram count axis (v277 §3.3)', () => {
  beforeEach(() => { TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }); });
  const axis = (el: HTMLElement) => [...el.querySelectorAll('.axis .ticks > span')].map((s) => s.textContent!.trim());

  it('runs from 0 to the full-width value and names what it counts', () => {
    const el = render([{ label: 'a', count: 3 }, { label: 'b', count: 12 }]);
    expect(axis(el)).toEqual(['0', 'trades', '12']);
    expect(el.querySelector('ul')!.getAttribute('aria-label')).toBe('trades');
  });

  it('ends at the fixed ceiling when one is given, and is not drawn without bins', () => {
    expect(axis(render([{ label: 'a', count: 60 }], { max: 100 }))).toEqual(['0', 'trades', '100']);
    expect(render([]).querySelector('.axis')).toBeNull();
  });

  it('shares the bars\' own columns, wide labels included', () => {
    expect(ruleBody(componentCss('app/ui/histogram.ts'), '.axis')).toContain('grid-template-columns: subgrid;');
  });
});
```

`scatter.spec.ts` (new):

```ts
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { ScatterComponent, ScatterPoint } from './scatter';

function render(points: ScatterPoint[]) {
  TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  const fixture = TestBed.createComponent(ScatterComponent);
  fixture.componentRef.setInput('points', points);
  fixture.componentRef.setInput('xLabel', 'MAE (R)');
  fixture.componentRef.setInput('yLabel', 'MFE (R)');
  fixture.detectChanges();
  return fixture.nativeElement as HTMLElement;
}
const texts = (el: HTMLElement, selector: string) => [...el.querySelectorAll(selector)].map((t) => t.textContent!.trim());

describe('ScatterComponent axes (v277 §3.3)', () => {
  it('ticks both axes and names both quantities', () => {
    const el = render([{ x: 0.5, y: 2, tone: 'pos' }, { x: 1, y: 0.4, tone: 'neg' }]);
    expect(texts(el, 'text.unit')).toEqual(['MFE (R)', 'MAE (R)']);
    expect(texts(el, 'text.tick.y')).toEqual(['0.0', '0.5', '1.0', '1.5', '2.0']);
    expect(texts(el, 'text.tick.x')[0]).toBe('0.0');
    expect(el.querySelectorAll('circle.pt')).toHaveLength(2);
  });

  it('puts a point at both maxima in the plot\'s corner, inside the box', () => {
    const el = render([{ x: 4, y: 10 }]);
    const width = Number(el.querySelector('svg')!.getAttribute('viewBox')!.split(' ')[2]);
    expect(Number(el.querySelector('circle.pt')!.getAttribute('cx'))).toBeLessThan(width);
    expect(Number(el.querySelector('circle.pt')!.getAttribute('cy'))).toBeGreaterThan(0);
  });

  it('draws nothing without points', () => {
    expect(render([]).querySelector('svg')).toBeNull();
  });
});
```

`dot-plot.spec.ts`, a second test in its describe:

```ts
it('ticks ExpR on the left and trades on a log scale below (v277 §3.3)', () => {
  const f = TestBed.createComponent(DotPlot);
  f.componentRef.setInput('points', [{ label: 'MACD', n: 140, value: .2 }]);
  f.componentRef.setInput('floor', 20);
  f.detectChanges();
  const texts = (s: string) => [...(f.nativeElement as HTMLElement).querySelectorAll(s)].map((t) => t.textContent!.trim());
  expect(texts('text.unit')).toEqual(['ExpR', 'Trades (log scale)']);
  expect(texts('text.tick.y')).toEqual(['−0.50', '0.00', '0.50']);
  expect(texts('text.tick.x')).toEqual(['1', '10', '100']);
});
```

`strip-plot.spec.ts`: both fixtures set `unit` to `'days held'`; the existing `'median 0.30d'` assertion stays (the suffix default). Add: `text.unit` reads `days held`, and for the values `.2 … .8` `text.axis-tick` reads `['0.0', '0.5']`; for groups with no values the first tick is `0.00` and nothing throws. The class is `axis-tick` because `.tick` is this chart's mark, drawn at 0.7 opacity.

`waterfall.spec.ts`: every fixture sets `unit` to `'Total R'`. Add to the containment describe:

```ts
  it('ticks the contribution axis under the last bar and names its unit (v277 §3.3)', () => {
    const el = render([{ label: 'MACD', value: 4 }, { label: 'RSI', value: -6 }]);
    const ticks = [...el.querySelectorAll('text.tick')];
    expect(el.querySelector('text.unit')!.textContent).toBe('Total R');
    expect(ticks.length).toBeGreaterThanOrEqual(2);
    const lastBar = Math.max(...[...el.querySelectorAll('rect.bar')].map((b) => Number(b.getAttribute('y')) + 12));
    for (const tick of ticks) expect(Number(tick.getAttribute('y')) - 12).toBeGreaterThan(lastBar - 1);
  });
```

In `attribution.spec.ts` assert `sb-waterfall text.unit` is `Total R`; in `execution.spec.ts` `sb-strip-plot text.unit` is `days held`, and with `efficiency.bins` set to `[{ lo: 0.5, count: 4 }]`, `efficiencyBins()` is `[{ label: '50%', count: 4 }]`; in `partials.spec.ts` `sb-waterfall text.unit` is `ExpR (R)` and `sb-strip-plot text.unit` is `sessions held`.

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/histogram.spec.ts --include src/app/ui/scatter.spec.ts --include src/app/ui/dot-plot.spec.ts --include src/app/ui/strip-plot.spec.ts --include src/app/ui/waterfall.spec.ts`
Expected: FAIL — `unit` is not an input of `Histogram` or `Waterfall`; no tick text anywhere.

- [ ] **Step 3: The histogram**

In `histogram.ts`: `/** What a bar counts, in words: "trades", "trades won (%)". */ readonly unit = input.required<string>();`; the private `tallest` becomes the protected `scaleMax` (same body, three readers); the `<ul>` gets `[attr.aria-label]="unit()"`; the tooltip row's label `'observations'` becomes `this.unit()`. After `</ul>`:

```html
      @if (bins().length) {
        <div class="axis"><span class="ticks"><span class="num">0</span><span>{{ unit() }}</span><span class="num">{{ scaleMax() }}</span></span></div>
      }
```

In `histogram.component.scss`:

```scss
/* v277 §3.3: the count axis, under the bars and on their own columns. */
.axis {
  grid-column: 1 / -1;
  grid-row: 2;
  display: grid;
  grid-template-columns: subgrid;
}
.ticks {
  grid-column: 2;
  display: flex;
  justify-content: space-between;
  gap: var(--space-4);
  padding-top: var(--space-4);
  border-top: calc(var(--chart-stroke-thin) * 1px) solid var(--border-strong);
  color: var(--text-secondary);
  font-size: var(--text-micro);
}
```

- [ ] **Step 4: The scatter and the dot plot**

`scatter.ts`, whole file:

```ts
import { ChangeDetectionStrategy, Component, ElementRef, computed, input, viewChild } from '@angular/core';

import { chartWidth } from './chart/chart-width';
import { TICK_GAP_X, axisGutter, lineChartTicks, tickLabels } from './chart/svg-axis';

export interface ScatterPoint { x: number; y: number; label?: string; tone?: 'pos' | 'neg' | 'muted'; }

const FALLBACK_W = 320, H = 220, TOP = 22, BOTTOM = 38, RIGHT = 20;
const FILL = { pos: 'var(--pos)', neg: 'var(--neg)', muted: 'var(--text-muted)' } as const;

/** Two quantities per trade, both from 0, each axis ticked and named (v277 §3.3). */
@Component({
  selector: 'sb-scatter',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (points().length) {
      <div class="plot" #plot>
        <svg [attr.viewBox]="'0 0 ' + w() + ' ' + h" width="100%" [attr.height]="h" role="img"
             [attr.aria-label]="points().length + ' trades plotted: ' + yLabel() + ' against ' + xLabel()">
          <text class="unit" x="0" y="12">{{ yLabel() }}</text>
          <line class="axis" [attr.x1]="left()" [attr.x2]="left()" [attr.y1]="top" [attr.y2]="base" />
          <line class="axis" [attr.x1]="left()" [attr.x2]="w() - right" [attr.y1]="base" [attr.y2]="base" />
          @for (t of yTicks(); track t.value) {
            <text class="tick y" [attr.x]="left() - 6" [attr.y]="y(t.value) + 4" text-anchor="end">{{ t.label }}</text>
          }
          @for (t of xTicks(); track t.value) {
            <text class="tick x" [attr.x]="x(t.value)" [attr.y]="base + 16" text-anchor="middle">{{ t.label }}</text>
          }
          <text class="unit" [attr.x]="w() - right" [attr.y]="h - 4" text-anchor="end">{{ xLabel() }}</text>
          @for (p of points(); track $index) {
            <circle class="pt" [attr.cx]="x(p.x)" [attr.cy]="y(p.y)" r="4" [attr.fill]="fill[p.tone ?? 'muted']"><title>{{ p.label }}</title></circle>
          }
        </svg>
      </div>
    }
  `,
  styleUrl: './scatter.component.scss',
})
export class ScatterComponent {
  readonly points = input.required<readonly ScatterPoint[]>();
  readonly xLabel = input.required<string>();
  readonly yLabel = input.required<string>();
  protected readonly h = H;
  protected readonly top = TOP;
  protected readonly right = RIGHT;
  protected readonly base = H - BOTTOM;
  protected readonly fill = FILL;
  private readonly plot = viewChild<ElementRef<HTMLElement>>('plot');
  protected readonly w = chartWidth(() => this.plot()?.nativeElement, FALLBACK_W);
  private readonly xMax = computed(() => Math.max(1, ...this.points().map((p) => p.x)));
  private readonly yMax = computed(() => Math.max(1, ...this.points().map((p) => p.y)));
  protected readonly yTicks = computed(() => labelled(lineChartTicks(0, this.yMax())));
  protected readonly left = computed(() => axisGutter(this.yTicks().map((t) => t.label)));
  protected readonly xTicks = computed(() =>
    labelled(lineChartTicks(0, this.xMax(), Math.floor((this.w() - this.left() - RIGHT) / TICK_GAP_X))));
  protected x(v: number): number { return this.left() + (v / this.xMax()) * (this.w() - this.left() - RIGHT); }
  protected y(v: number): number { return TOP + (1 - v / this.yMax()) * (H - TOP - BOTTOM); }
}

function labelled(ticks: readonly number[]): { value: number; label: string }[] {
  const labels = tickLabels(ticks);
  return ticks.map((value, i) => ({ value, label: labels[i] }));
}
```

`scatter.component.scss`, whole file (`dot-plot.component.scss` gets the `.unit` and `.tick` rules too, its others stay):

```scss
.plot {
  position: relative;
}
svg {
  display: block;
}
.axis {
  stroke: var(--border-strong);
  stroke-width: 1;
}
.unit,
.tick {
  fill: var(--text-secondary);
  font-size: var(--text-micro);
}
.tick {
  font-family: var(--font-num);
  font-variant-numeric: tabular-nums;
}
```

`dot-plot.ts`: `W`, `H`, `PAD` become `const FALLBACK_W = 320, H = 204, TOP = 22, BOTTOM = 38, RIGHT = 12;` and the drawing takes `w = chartWidth(() => this.hostRef()?.nativeElement, FALLBACK_W)` with `hostRef = viewChild<ElementRef<HTMLElement>>('host')`, as `strip-plot.ts` does. The class members that change:

```ts
  protected readonly yTicks = computed(() => lineChartTicks(-this.yAbs(), this.yAbs()).map((value) => ({ value, label: this.format()(value) })));
  protected readonly left = computed(() => axisGutter(this.yTicks().map((t) => t.label)));
  /** Decades: the x scale is a logarithm of the trade count. */
  protected readonly xTicks = computed(() => [1, 10, 100, 1000, 10_000].filter((n) => n <= this.xMax()));
  protected x(n: number): number {
    return this.left() + (Math.log10(Math.max(1, n)) / Math.log10(this.xMax())) * (this.w() - this.left() - RIGHT);
  }
  protected y(v: number): number { const a = this.yAbs(); return TOP + ((a - v) / (2 * a)) * (H - TOP - BOTTOM); }
```

In its template `pad.l`/`pad.r`/`pad.t`/`h-pad.b` become `left()`, `right`, `top`, `base` (`= H - BOTTOM`), `w` becomes `w()`, and after the zero line it draws:

```html
<text class="unit" x="0" y="12">{{ yLabel() }}</text>
<line class="axis" [attr.x1]="left()" [attr.x2]="left()" [attr.y1]="top" [attr.y2]="base" />
<line class="axis" [attr.x1]="left()" [attr.x2]="w() - right" [attr.y1]="base" [attr.y2]="base" />
@for (t of yTicks(); track t.value) { <text class="tick y" [attr.x]="left() - 6" [attr.y]="y(t.value) + 4" text-anchor="end">{{ t.label }}</text> }
@for (n of xTicks(); track n) { <text class="tick x" [attr.x]="x(n)" [attr.y]="base + 16" text-anchor="middle">{{ n }}</text> }
<text class="unit" [attr.x]="w() - right" [attr.y]="h - 4" text-anchor="end">Trades (log scale)</text>
```

- [ ] **Step 5: The strip plot and the waterfall**

Both grow by `const AXIS_H = 22;` and draw one row under the plot. Both stylesheets get the `.unit, .tick` text rules above, with `.axis-tick` in place of `.tick` in the strip plot.

`strip-plot.ts`: `readonly unit = input.required<string>();` (the axis words) and `readonly suffix = input('d');`, which the median text and the tooltip now read. `rowsHeight = computed(() => Math.max(1, this.groups().length) * ROW + 6)`, `height = rowsHeight() + AXIS_H`, and

```ts
  protected readonly ticks = computed(() => {
    const values = lineChartTicks(0, this.max(), Math.floor((this.w() - LABEL_W - PAD) / TICK_GAP_X));
    const labels = tickLabels(values);
    // The last tick may sit at the box's edge: it ends there instead of straddling it.
    return values.map((value, i) => ({ value, label: labels[i], anchor: this.x(value) > this.w() - PAD - 20 ? 'end' : 'middle' }));
  });
```

```html
<line class="base" [attr.x1]="labelW" [attr.x2]="w() - pad" [attr.y1]="rowsHeight()" [attr.y2]="rowsHeight()" />
<text class="unit" [attr.x]="labelW - 6" [attr.y]="rowsHeight() + 16" text-anchor="end">{{ unit() }}</text>
@for (t of ticks(); track t.value) { <text class="axis-tick" [attr.x]="x(t.value)" [attr.y]="rowsHeight() + 16" [attr.text-anchor]="t.anchor">{{ t.label }}</text> }
```

`waterfall.ts`: `readonly unit = input.required<string>();`, `rowsHeight = computed(() => (this.steps().length + 1) * ROW)`, `height = rowsHeight() + AXIS_H`; the zero line ends at `rowsHeight()`; the ticks print in the caller's `format()` and are centred, since `VALUE_W` already keeps 44px free on each side:

```ts
  protected readonly ticks = computed(() => {
    const { min, max } = this.domain();
    return lineChartTicks(min, max, Math.floor((this.width() - LABEL_W - 2 * PAD - 2 * VALUE_W) / TICK_GAP_X));
  });
```

```html
<line class="zero" [attr.x1]="x(domain().min)" [attr.x2]="x(domain().max)" [attr.y1]="rowsHeight()" [attr.y2]="rowsHeight()" />
<text class="unit" [attr.x]="labelW - 6" [attr.y]="rowsHeight() + 16" text-anchor="end">{{ unit() }}</text>
@for (t of ticks(); track t) { <text class="tick" [attr.x]="x(t)" [attr.y]="rowsHeight() + 16" text-anchor="middle">{{ format()(t) }}</text> }
```

`domain` becomes protected. The axis lines are drawn before the bars, so the first `line.zero` stays the vertical one.

- [ ] **Step 6: The callers**

| Call site | Change |
|---|---|
| `attribution.ts` waterfall | `unit="Total R"` |
| `partials.ts` waterfall, histogram, strip plot | `unit="ExpR (R)"`; `unit="trades"`; `unit="sessions held" suffix=" sessions"` |
| `execution.ts` strip plot, histogram | `unit="days held"`; `unit="trades"`. `efficiencyBins` labels name their quantity: `` label: `${Math.round(b.lo * 100)}%` `` |
| `edge.ts` calibration | `unit="trades won (%)"` |
| `overview.ts` R distribution | `unit="trades"` |
| `pipeline.ts` three histograms | `unit="plans"` |
| `gallery.ts` | `unit="trades"` on both histograms, `unit="days held"` on the strip plot, `unit="ExpR (R)"` on the waterfall |

- [ ] **Step 7: Run the tests and the gates**

Run the Step 2 command with `--include src/app/ui/motion/draw-in.spec.ts --include src/app/ui/long-press.spec.ts --include src/app/ui/svg-colour.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/text-styles.spec.ts --include "src/app/workspaces/analytics/tabs/*.spec.ts" --include src/app/workspaces/gallery/gallery.spec.ts` added.
Expected: PASS, 0 failed. Test names in `tests/.audit-keep.toml` (one each in the histogram, strip-plot and waterfall specs) are unchanged, so no key moves.

- [ ] **Step 8: Look at the text at three widths**

Against a local instance of this branch's build: `node frontend/scripts/browse.mjs shots --out logs/v277-r3/72b --path "/insights/analytics?tab=partials" --widths 390,768,1440 --clip "sb-waterfall"`, then the same with `--clip "sb-strip-plot"`.
Expected: no two tick labels touch and none is cut at the box's edge.

- [ ] **Step 9: Commit**

`git grep -nP "\x08" -- frontend/src frontend/scripts` prints nothing first.

```bash
git add frontend/src/app/ui frontend/src/app/workspaces/analytics/tabs frontend/src/app/workspaces/gallery/gallery.ts
git commit -m "feat(ui): histogram, scatter, dot plot, strip plot and waterfall draw axes and units (V277-72b)"
```

# Phase 45: docs, mirrors and the release check

### Task V277-73: Docs and mirrors: ui-design, AGENTS.md, skills, guide

**Model:** haiku — prose replacements given word for word, a byte count, and searches whose expected result is stated.

**Files:**
- Modify: `docs/claude/ui-design.md`, `AGENTS.md`
- Modify only if Step 1 finds a hit: `.claude/skills/**`, `.claude/agents/**` (then `python scripts/dev/sync_codex.py`), `docs/guide/*.md`, `docs/claude/*.md`

**Interfaces:**
- Consumes: every behaviour task of release 3 (V277-54..V277-72b): the bar's `h1.bar-title`, `live-state.ts` as the one place that words a state, "Open activity", the audit's `status` and `title` checks (V277-66), `v277-bar-check.mjs` (V277-66c), chart units (V277-72c, V277-72b), `sb-chart-toolbar` (V277-71, V277-71b).
- Produces: documentation only. `CLAUDE.md` is not edited (199 lines, limit under 200, and it names nothing this release deletes).

- [ ] **Step 1: Search for stale names**

```bash
git grep -nE "sb-live-strip|live strip|live-column|live column|edge tab|fold strip|live-sheet|DockState|shell\.dock|alarm-chip|killswitch-chip|shock-pill|intraday-pill|regime-banner|trend strip|sb-breadcrumb|breadcrumb|dockVerdict|\`dock\`|MARKET_CHIP_TEXT|page subtitle" -- .claude AGENTS.md CLAUDE.md .agents .codex docs/claude docs/guide
git grep -niE "top bar|status chip|killswitch chip|ticker tape" -- docs/guide frontend/src/app/workspaces/guide
```

Expected: the first prints only `docs/claude/ui-design.md` (the audit paragraph) and `AGENTS.md` (`` `dock` ``); the second nothing. Any other hit that describes the deleted interface is rewritten here to the wording of Step 2; a hit under `.claude/skills` or `.claude/agents` is followed by `python scripts/dev/sync_codex.py` in the same commit.

- [ ] **Step 2: `docs/claude/ui-design.md`**

1. The sentence `The layout audit's "sub-11px text" check stays at 11px until releases 2–3 of v277 own the chart and SVG text (v277 decision 4).` becomes `The layout audit's "sub-11px text" check stays at 11px, a floor under rounding, not the design size (v277 decision 4).`
2. After the bullet that starts `- Colour has one meaning each` add:

```markdown
- **One top bar, one `<h1>` (v277 §3.1).** `header.topbar` is 48px from 1024px and 56px below. It carries the parent
  link (from 640), the page's only `<h1>`, the index figures the width allows, the status button, search and the
  profile menu. The heading is `RouteTitleService.heading()`: a page that shows a record calls `setDetail`, and never
  draws an `<h1>` itself (only the public Credit page and sign-in do). Only the title may end in "…", and it keeps
  96px. Section tabs and page actions stay in the page. The tape is the Dashboard's.
- **System states are worded in one place (v277 §3.2).** `shell/live/live-state.ts` ranks and words every state; the
  status button shows the most serious one and "+n" for the rest, and ranks 1 to 5 are also banners. A new state is a
  rank there with its test, never a new chip in the bar or a page. "Open activity" in its menu opens the Live panel
  as a drawer from 640 and a bottom sheet below.
- **Charts draw their axes and name their unit (v277 §3.3).** An SVG or HTML chart with an x or y quantity takes a
  required `unit` (words, "ExpR (R)"), ticks round values with `lineChartTicks` and draws at its box's width
  (`chartWidth`), so tick text is never scaled. Exempt, because they label their values: sparkline, donut, gauge, bar
  list, heatmap, exposure strip. A candle body is at most 12px wide. Amber on a price chart is the entry line alone;
  indicators take `--chart-1` and `--chart-2`. Range, interval, layers and fullscreen sit on `sb-chart-toolbar`; a
  chart's own controls go in its `[chart-controls]` slot.
```

3. In the layout-audit bullet, `must exit 0 at 390, 768 and 1440.` becomes `must exit 0 at 390, 640, 768, 1023, 1024 and 1440 (\`--widths\`; the \`title\` check is judged at 390, 640 and 1024).`
4. In the same bullet, the passage from `` and (`dock`, v203) at 1024px and wider `` up to `stays inside the viewport.` becomes:

```markdown
(`status`, v277) once per width the status menu and then "Open activity" open
  inside the viewport, unclipped, with 44px targets on touch, and (`title`,
  v277) the bar's `<h1>` is at least 96px wide.
```

   The comma before that passage and the sentence after it ("The checks run on every route and tab.") stay.
5. In the `` (`open`, v254/v255) `` passage, `the live pill's STALE and CLOSED states` (or the words release 2 left there) becomes `the live pill's old-price and "Market closed" states`.
6. After the layout-audit bullet add:

```markdown
- **A change to the top bar also runs the stressed bar (v277):**
  `node frontend/scripts/v277-bar-check.mjs --base http://localhost:1234` fills the bar with the longest title, a
  viewer, voice waiting for its tap and two raised states at five widths, and fails on anything clipped but the
  title. It signs in as the viewer (`AUDIT_VIEWER_USERNAME` / `AUDIT_VIEWER_PASSWORD`); `--session admin` runs without one.
```

- [ ] **Step 3: `AGENTS.md`**

Codex reads at most 32,768 bytes of it, as git stores it. Release 2 (V277-52) and v281 (V281-17) each add a clause, so this entry gets shorter: the detail lives in `ui-design.md`. Measure first:

```bash
python -c "print(len(open('AGENTS.md', 'rb').read().replace(b'\r\n', b'\n')))"
```

Replace the whole `` - `ui-design.md`: … `` entry, from its bullet to `one page per task.`, with:

```markdown
- `ui-design.md`: any screen, table or pager: phone, tablet and desktop
  together; tables page 5/10/20/50/100/All (10 desktop, 5 tablet/phone); text
  >= 12.5px via tokens, SB Desk Sans/Mono, normal case; `--warn` only with the
  glyph and words; 44px targets on touch (`.sb-hit`); one top bar with the
  page's only `<h1>`; states worded in `live-state.ts`; charts name their unit;
  motion only the 17 §2.6 keyframes. Before merging a UI change
  `node frontend/scripts/layout-audit.mjs --base http://localhost:1234` exits 0
  (`--theme navy` for colour, `--session anonymous|viewer` for public pages,
  `--mid-transition` for motion); allow-list entries need reason and date, never
  `hint`, `rail-label`, `status`, `title`. UI: `shots --clip <css selector>`,
  one page per task.
```

Measure again. Expected: lower than before, and at most 32,600, so v281's 78-byte clause still fits whichever lands second. If it is higher, cut words in this entry only; never drop another entry.

- [ ] **Step 4: The guide**

```bash
python scripts/dev/guide_sources.py "$(git merge-base main HEAD)..HEAD"
```

Expected: `guide: no chapter sources touched` (every chapter's `sources:` is Python, and this release changes none). Then the close-out commit records `guide: no reader-visible change`. If it names a chapter, update that chapter's text to what the branch does and set its `reviewed_for:` to the `bot` value in `VERSION.json`.

- [ ] **Step 5: Verify**

Run: `python scripts/dev/sync_codex.py --check`
Then: `python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py`
Then: `wc -l CLAUDE.md` and Step 1's first command again.
Expected: no drift; PASS, 0 failed; 199 lines; the search prints nothing.

- [ ] **Step 6: Commit**

Add any file under `.claude/`, `.agents/`, `.codex/` or `docs/guide/` that Step 1 or 4 changed.

```bash
git add docs/claude/ui-design.md AGENTS.md
git commit -m "docs(v277): one top bar, the status button, chart axes and the audit's new checks in ui-design and AGENTS.md (V277-73)"
```

### Task V277-74: Release check: audits, stressed bar, before/after screenshots, partner review, release

**Model:** sonnet — runs the documented tools in a fixed matrix and judges the results against stated limits; run by the controller, because it asks the partner and pushes.

**Files:**
- No tracked file changes in Steps 1–8; output goes to the git-ignored `logs/v277-r3/` and `logs/v252-shots/`. A finding becomes a fix task the controller adds (one page per task, `docs/claude/ui-design.md` § UI tasks) and its check runs again.
- Modify in Step 10, on `main`: `VERSION.json`, then `swingbot/admin/version_history.json`.

**Interfaces:**
- Consumes: every other release-3 task on the branch; `layout-audit.mjs` with `status` and `title` (V277-66); `v277-bar-check.mjs` (V277-66c); `v249-as-of-mark-check.mjs` as re-pointed by V277-58b and V277-63c (only `node --check`ed until now); the screenshot plan's `activity` state (V277-63c).
- Produces: the release-3 evidence for the close-out, and the green start gate of v278.

No step runs a full suite; CI does, after the push.

- [ ] **Step 1: The branch is complete and the v278 gates hold**

```bash
git status --short; git log --oneline main..HEAD | wc -l
git grep -n "<h1" frontend/src/app/ui/page.ts                                     # A1: empty
git grep -n "workspace h1" frontend/src/app/shell/route-focus.ts                  # A2: empty
git grep -n "live-column" frontend/src/app/shell/shell.html                       # A3: empty
git grep -n "Killswitch unknown" frontend/src/app/shell                           # A4: non-empty
git grep -n "topbar-h" frontend/src/app/shell/shell.component.scss frontend/src/styles   # A5: 48px, 56px below 1024
git grep -ln "sb-chart-toolbar" frontend/src/app/workspaces/trades/why/plan-chart.ts frontend/src/app/workspaces/watchlist/ticker-detail.ts   # A12: both
git grep -n "12" frontend/src/app/workspaces/dashboard/panels/equity-candles.model.ts   # A13: EQUITY_LINE_BELOW
git grep -nE "sb-as-of-mark|header class=\"bar\"" frontend/src/app/ui/page.ts     # both kept
git grep -n "sb-section-tabs" frontend/src/app/shell/shell.html                   # kept
git grep -nP "\x08" -- frontend/src frontend/scripts                              # empty
```

Expected: as each comment says, and a clean tree. A5's other half, the tape on the Dashboard only and from 640, is read off Step 6's shots.

- [ ] **Step 2: The before set, from `main` as it stands**

In the **main checkout** (no edits there; everything written is git-ignored): run `/replicate-prod-db` (the shared `swing-db` container), check that `.env`'s `DATABASE_URL` points at it (never print it), then:

```bash
npm --prefix frontend run build
cp -r frontend/dist/frontend/browser/. swingbot/admin/static/app/
```

Start `python admin_ui.py` with `run_in_background`. The `main-*.js` named in `swingbot/admin/static/app/index.html` must exist in `frontend/dist/frontend/browser/`. Then:

```bash
python scripts/dev/ui_screenshot_diff.py capture --label v277-r3-before --record-har --base http://localhost:1234
```

Expected: exit 0. Stop that `admin_ui.py` by its task id. Copy `logs/v252-shots/har/` and `logs/v252-shots/v277-r3-before/` into the worktree's `logs/v252-shots/`, so the after set replays the same answers.

- [ ] **Step 3: Serve the branch's build**

In the **worktree**, with `.env` pointing at the same replica: the same build and copy, `python admin_ui.py` in the background, the same bundle check (a stale bundle makes every later step measure `main`), then `node frontend/scripts/browse.mjs login --base http://localhost:1234`.

- [ ] **Step 4: Layout audits, both themes, every session**

640 is in the widths because the `title` floor is judged there.

```bash
mkdir -p logs/v277-r3
for theme in desk navy; do
  for mode in "--open detail,dialog,fullscreen" "--session viewer" "--session anonymous"; do
    tag=$(echo "$mode" | tr -cd 'a-z')
    node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --widths 390,640,768,1023,1024,1440 \
      --theme "$theme" $mode > "logs/v277-r3/audit-$theme-$tag.txt" 2>&1
    echo "$theme $tag exit=$?"
  done
done
```

Expected: six lines, each `exit=0`. A viewer run without `AUDIT_VIEWER_USERNAME` and `AUDIT_VIEWER_PASSWORD` in `.env` exits 2: report "viewer audit owed", never a pass. For an `exit=1` read only the findings (`grep -n "FAIL" <file> | head -40`). This release can cause in particular: `status` (`not-opened`, `overflow`, `clipped`, `tap-under-44`), `title` (`title-under-96` at 390 or 640 with a long heading), and `clipped` or `overflow` on an Analytics tab whose charts now have a label column. A finding is fixed; the allow-list is not edited here.

- [ ] **Step 5: The stressed bar, the as-of mark and the bar alignment**

```bash
node frontend/scripts/v277-bar-check.mjs --base http://localhost:1234 --session admin --out logs/v277-r3/bar-admin; echo "admin exit=$?"
node frontend/scripts/v277-bar-check.mjs --base http://localhost:1234 --session viewer --out logs/v277-r3/bar-viewer; echo "viewer exit=$?"
node frontend/scripts/v249-as-of-mark-check.mjs --base http://localhost:1234 --out logs/v277-r3/as-of; echo "as-of exit=$?"
node frontend/scripts/v246-bar-alignment-check.mjs --base http://localhost:1234; echo "alignment exit=$?"
```

Expected: `10/10 passed` twice; the as-of check passes at 390, 768 and 1440, its degraded case through "Open activity"; the alignment check passes, the Dashboard's `sb-equity-candles .controls` included. The viewer half exits 2 without the two `AUDIT_VIEWER_*` variables: record **"viewer half of the stressed bar owed"** in the report and the close-out. The spec asks for a viewer in that test, so the admin run does not replace it, and the partner hears of it in Step 7. Look at the `bar-*.png` at 390 and 1024: only the title ends in "…".

- [ ] **Step 6: The after set, compared**

```bash
python scripts/dev/ui_screenshot_diff.py capture --label v277-r3-after --replay-har --base http://localhost:1234
python scripts/dev/ui_screenshot_diff.py compare --before v277-r3-before --after v277-r3-after
python scripts/dev/ui_screenshot_diff.py review --before v277-r3-before --after v277-r3-after
```

Expected: capture exits 0 (exit 2 names a route whose recorded answers are missing: report it, never record new ones for the after label); `compare` exits 1, pages changed by design; `review` writes `logs/v252-shots/review/index.html`. The only one-sided shots are `live-sheet` (before) and `activity` (after). Check on the after set that the tape shows on the Dashboard alone and not at 390, and that no Analytics chart has touching or cut tick labels.

- [ ] **Step 7: The partner looks, before anything is pushed**

Name the before/after pairs for the Dashboard, Trades and the trade detail (the `row-actions` state) at 390 and 1440, in both themes, plus the open status menu (`node frontend/scripts/browse.mjs shots --out logs/v277-r3/menu --path /dashboard --widths 390,1440 --click "header.topbar button.status-trigger"`). Give the partner the review page's absolute path and any item owed from Steps 4 and 5, then ask with `AskUserQuestion`: "Release 3 as shown: accept it (Recommended)", "Change something first", "Stop here". Mention `--chart-2`, the burnt orange 13.8 from `--warn` that part 8 flagged for a look. Without an acceptance the task stops here.

- [ ] **Step 8: Stop what was started**

Stop the worktree's `admin_ui.py` by its task id and confirm that no Chromium started by Steps 2–7 is still running. `git status --short` prints nothing in either checkout.

- [ ] **Step 9: Review and merge on `main`**

Run `/panel` with the roles of the spec's `**Panel:**` line over `main...<branch>` and the results above; a `BLOCKING` finding stops the release. Then merge into `main` by the `worktree-lifecycle` skill (it checks for a concurrent session first). Do not push yet.

- [ ] **Step 10: Bump and regenerate**

The index says `Bump: ui minor`. Read `VERSION.json` on `main` now, after the merge; never take a number from this plan or from memory. Raise the `ui` line's minor by one, set its patch to 0, set `ui_updated` to now in the existing format, leave `bot` and `bot_updated` alone. `<ui>` below is the value just written:

```bash
git add VERSION.json
git commit -m "release(ui): <ui> -- one top bar, the status button and chart axes (v277 release 3)"
python scripts/dev/build_version_matrix.py
git add swingbot/admin/version_history.json
git commit -m "chore(ui): <ui> -- one top bar, the status button and chart axes (v277 release 3)"
```

Two commits, in that order: the matrix is built from the bump commit.

- [ ] **Step 11: Show the log, ask, push**

```bash
git fetch origin
git log --oneline origin/main..main
```

Show the partner that list, which may hold other sessions' commits too, and ask with `AskUserQuestion` whether to push it. Say that a green pipeline deploys by itself, so a yes to the push is a yes to the deploy. **Push only after the yes:** `git push origin main`. A rejected push means `origin/main` moved: fetch, integrate, recompute the bump if `VERSION.json` changed, and show the list again.

- [ ] **Step 12: Watch CI**

```bash
gh run list --branch main --limit 1 --json databaseId,status,conclusion
gh run watch <id> --exit-status        # run_in_background
```

Expected: exit 0. Red: `gh run view <id> --log-failed` into the session scratchpad, read only the failing test names and assertions, fix each and run it alone (`testrun.py file …` or `ng-test.mjs --include …`), commit scoped, and push again (the yes in Step 11 covers fixes for this run). A failing deploy job touches production: stop and tell the partner (`docs/claude/working-conventions.md` § Pipeline watch).

- [ ] **Step 13: Report, then close out**

The report carries: the ten gate lines of Step 1; the six audit exit codes with any finding by route, width and check; the four exit codes of Step 5; the `compare` summary and review path; the partner's two answers; the released `ui` version; the CI run id and result; and every item owed (the viewer runs, if `AUDIT_VIEWER_*` were missing). Then run `/close-out` for the documents, skill alignment and worktree; its bump step is already done by Step 10. v278 may start: its assumptions A1–A5, A12 and A13 were checked in Step 1.
