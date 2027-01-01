# v283 — Analytics consolidation — part 5: chart kit, skyline, luck band, Tickers tab, release 1 check

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2027-01-01-v283-analytics-consolidation-design.md](../specs/2027-01-01-v283-analytics-consolidation-design.md) (§ 3, § 6, § 8, § 9)
**Mockup:** `docs/superpowers/specs/v283-mockups/1-analytics-tabs.html` (look only; the spec text wins)

Global constraints, shared contracts (S3, S10 to S12, C1 to C4), the **v278 assumptions** table, parallelisation and
the task ledger live in the index: [2027-01-01-v283-analytics-consolidation_0-index.md](2027-01-01-v283-analytics-consolidation_0-index.md).
Order: V283-18, V283-19, V283-20, V283-21, V283-22, V283-23, on the plan's worktree branch.

Commands used below, from the repository root (never `cd frontend`):

- Angular spec: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/<path>.spec.ts`
- Spec type check: `frontend/node_modules/.bin/tsc -p frontend/tsconfig.spec.json --noEmit`

Two facts the component tests rely on. jsdom has no layout and no `PointerEvent`: a chart is drawn at its fallback
width, `getBoundingClientRect()` is all zeros (so `clientX` is the chart's own x), and a pointer event is a `MouseEvent`
with `pointerType` added (`ui/chart/touch-crosshair.spec.ts`, `fire`). `.sr-only` is not a global class: each
component's SCSS declares it, as `ui/async.component.scss` does.

# Phase 5 — Tickers

### Task V283-18: Chart kit: nearest mark, arrow keys, label fitting; caveat line

**Model:** sonnet — small pure functions, but the label rule is used by every later chart and must be right once.

**Files:**
- Create: `frontend/src/app/ui/chart/marks.ts`, `frontend/src/app/ui/chart/marks.spec.ts`
- Create: `frontend/src/app/ui/caveat-line.ts`, `frontend/src/app/ui/caveat-line.component.scss`, `frontend/src/app/ui/caveat-line.spec.ts`
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts` (one demo line; `gallery.spec.ts` demands it)

**Interfaces:**
- Consumes: `PERFORMANCE_CAVEAT` from `ui/stat-tile.ts`.
- Produces (C1, C2; used by V283-19, 20, 21 and by parts 6, 7 and 9):

```ts
/** Index of the mark nearest to a point; by x alone when `y` is not given. -1 with no marks; a tie keeps the first. */
export function nearestMark(marks: readonly { x: number; y?: number }[], x: number, y?: number): number;
/** The index a key moves to: Right/Down next, Left/Up previous, Home, End; clamped. null = not handled. */
export function stepMark(current: number, count: number, key: string): number | null;
export interface ChartLabel {
  x: number; width: number; anchor: 'start' | 'middle' | 'end';
  /** The higher number wins a collision; a tie keeps the earlier label. */
  priority: number;
  /** Baseline and line height. Without them a label collides with every other one, as on a single row. */
  y?: number; height?: number;
}
/** Which labels to draw: none outside `box`, none closer than `gap` to a label that outranks it. In input order. */
export function fitLabels(labels: readonly ChartLabel[], box: { left: number; right: number }, gap?: number): boolean[];
/** What to pass as the tooltip's `hostWidth`: it flips at 70% of it, which is too late in a chart under 480px. */
export function flipWidth(width: number): number;
```

  and `<sb-caveat-line>` (class `CaveatLine`), no inputs.

`y` / `height` on a label and `flipWidth` extend C1 without changing it: a caller that leaves them out gets the
index's behaviour.

- [ ] **Step 1: Write the failing tests**

`marks.spec.ts`:

```ts
import { describe, expect, it } from 'vitest';

import { ChartLabel, fitLabels, flipWidth, nearestMark, stepMark } from './marks';

describe('nearestMark (v283 §8)', () => {
  const marks = [{ x: 10, y: 100 }, { x: 20, y: 0 }, { x: 40, y: 100 }];
  it('goes by x alone without a y, so a column needs no exact hit', () => {
    expect([-50, 14, 16, 29, 31, 999].map((x) => nearestMark(marks, x))).toEqual([0, 0, 1, 1, 2, 2]);
  });
  it('goes by distance with a y', () => expect(nearestMark(marks, 20, 90)).toBe(0));
  it('keeps the first of a tie, and answers -1 with no marks', () => {
    expect(nearestMark(marks, 15)).toBe(0);
    expect(nearestMark([], 5)).toBe(-1);
  });
});

describe('stepMark (v283 §8)', () => {
  it.each([
    [0, 'ArrowRight', 1], [1, 'ArrowDown', 2], [2, 'ArrowRight', 2], [1, 'ArrowLeft', 0], [0, 'ArrowUp', 0],
    [1, 'Home', 0], [0, 'End', 2], [-1, 'ArrowRight', 0], [-1, 'ArrowLeft', 0],
    [1, 'Tab', null], [1, 'Enter', null], [1, 'a', null],
  ] as const)('from %i, %s goes to %s of three', (from, key, to) => expect(stepMark(from, 3, key)).toBe(to));
  it('handles nothing with no marks', () => expect(stepMark(-1, 0, 'ArrowRight')).toBeNull());
});

describe('fitLabels (v283 §8)', () => {
  const at = (x: number, over: Partial<ChartLabel> = {}): ChartLabel =>
    ({ x, width: 40, anchor: 'middle', priority: 0, ...over });
  const box = { left: 0, right: 200 };

  it('keeps labels that are clear of each other, and drops the less important of two that collide', () => {
    expect(fitLabels([at(30), at(100), at(170)], box)).toEqual([true, true, true]);
    expect(fitLabels([at(60), at(80, { priority: 2 }), at(170)], box)).toEqual([false, true, true]);
    expect(fitLabels([at(60), at(80)], box)).toEqual([true, false]);
  });
  it('counts the gap: 46px between centres fits a 40px label with 6px of air, 45 does not', () => {
    expect(fitLabels([at(60), at(106)], box)).toEqual([true, true]);
    expect(fitLabels([at(60), at(105)], box)).toEqual([true, false]);
    expect(fitLabels([at(60), at(105)], box, 0)).toEqual([true, true]);
  });
  it('drops a label that would leave the chart, whatever its priority', () => {
    expect(fitLabels([at(10, { priority: 9 }), at(10, { anchor: 'start' }), at(195, { anchor: 'end' })], box))
      .toEqual([false, true, true]);
  });
  it('lets a dropped label block nothing', () => {
    expect(fitLabels([at(60, { priority: 2 }), at(80, { priority: 1 }), at(110)], box)).toEqual([true, false, true]);
  });
  it('compares two rows only where they touch', () => {
    const row = (y: number) => at(60, { y, height: 14 });
    expect(fitLabels([row(20), row(34)], box)).toEqual([true, true]);
    expect(fitLabels([row(20), row(33)], box)).toEqual([true, false]);
    expect(fitLabels([row(20), at(60)], box)).toEqual([true, false]);
  });
  it('answers an empty list', () => expect(fitLabels([], box)).toEqual([]));
});

it('flipWidth turns the tooltip at the middle of a narrow chart, at 70% of a wide one', () => {
  expect(flipWidth(326) * 0.7).toBeCloseTo(163);
  expect(flipWidth(480)).toBe(480);
});
```

`caveat-line.spec.ts`:

```ts
it('shows the caveat as text, not as a hint', () => {
  TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  const fixture = TestBed.createComponent(CaveatLine);
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  expect(el.textContent!.trim()).toBe(PERFORMANCE_CAVEAT);
  expect(el.querySelector('sb-hint, [title]')).toBeNull();
});
```

- [ ] **Step 2: Run them to see them fail**

Run the Angular spec command for `ui/chart/marks` and `ui/caveat-line`.
Expected: a build error, `Could not resolve "./marks"`.

- [ ] **Step 3: Implement**

`marks.ts` imports nothing (pure, no Angular). `fitLabels` visits the labels by priority, highest first, input order on
a tie. The horizontal box of a label follows its anchor (`start`: x to x + width; `middle`: half each side; `end`:
x − width to x). Two boxes collide when they are closer than `gap` (default 6) and either label has no `y` or
`height`, or `|y1 − y2| < max(height1, height2)`. `flipWidth(w)` is `w < 480 ? w * 0.5 / 0.7 : w`.

`caveat-line.ts`: `OnPush`, template `<p class="caveat">{{ text }}</p>`, `text = PERFORMANCE_CAVEAT`. SCSS: host
`display: block`; `.caveat` has margin 0, `color: var(--text-muted)`, `font-size: var(--text-table)`.

`gallery.ts`: import `CaveatLine` and put `<sb-caveat-line />` directly before the `<sb-scatter` line.

- [ ] **Step 4: Run them to see them pass**

Run the Angular spec command for `ui/chart/marks`, `ui/caveat-line`, `ui/type-gates` and
`workspaces/gallery/gallery`. Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/chart/marks.ts frontend/src/app/ui/chart/marks.spec.ts frontend/src/app/ui/caveat-line.ts frontend/src/app/ui/caveat-line.component.scss frontend/src/app/ui/caveat-line.spec.ts frontend/src/app/workspaces/gallery/gallery.ts
git commit -m "feat(ui): chart marks kit and a visible caveat line (v283)"
```

### Task V283-19: `sb-skyline`

**Model:** sonnet — one new SVG component; the geometry rules and the pointer behaviour are pinned by the tests.

**Files:**
- Create: `frontend/src/app/ui/skyline.ts`, `frontend/src/app/ui/skyline.component.scss`, `frontend/src/app/ui/skyline.spec.ts`
- Modify: `frontend/src/app/ui/svg-colour.spec.ts` (`SVG_PRIMITIVES` gains `'skyline'`)
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts` (demo)

**Interfaces:**
- Consumes: `nearestMark`, `stepMark`, `fitLabels`, `flipWidth` (V283-18); `chartWidth(host, fallback)`; `lineChartTicks(min, max, count)`, `tickLabels(ticks)`, `axisGutter(labels)` from `ui/chart/svg-axis.ts`; `ChartTooltip`, `HoverState`; `DrawIn`; `fixed` from `ui/format.ts`.
- Produces (C3, used by V283-21):

```ts
export interface SkylineColumn { key: string; value: number; n: number; faded: boolean; detail: string }
// <sb-skyline [columns] unit label [format]>   class Skyline
readonly columns = input.required<readonly SkylineColumn[]>();
readonly unit = input.required<string>();        // in words, drawn on the chart: "Total R"
readonly label = input.required<string>();       // the chart's accessible name
readonly format = input<(v: number) => string>((v) => fixed(v, 1));
```

Look: mockup `1-analytics-tabs.html`, `skyline(w)` at lines 176 to 181, without its "41 ahead / 48 behind" texts (the
tab's sentence says it). The columns arrive in the order to draw; the component never sorts.

- [ ] **Step 1: Write the failing tests (`skyline.spec.ts`)**

```ts
const col = (key: string, value: number, n = 30): SkylineColumn =>
  ({ key, value, n, faded: n < 20, detail: n < 20 ? 'Few trades' : '' });
const FOUR = [col('RKLB', 14.5), col('NVDA', 3, 12), col('IBM', -1), col('AMZN', -9, 41)];

function render(columns: SkylineColumn[]) {
  TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  const fixture = TestBed.createComponent(Skyline);
  fixture.componentRef.setInput('columns', columns);
  fixture.componentRef.setInput('unit', 'Total R');
  fixture.componentRef.setInput('label', 'Total R of every ticker, best to worst');
  fixture.componentRef.setInput('format', (v: number) => `${signed(v, 1)}R`);
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  const plot = el.querySelector<HTMLElement>('.plot')!;
  const rects = () => [...el.querySelectorAll<SVGRectElement>('rect.col')];
  const num = (r: Element, name: string) => Number(r.getAttribute(name));
  const centre = (i: number) => num(rects()[i], 'x') + num(rects()[i], 'width') / 2;
  /** The tooltip's pieces joined by a space: adjacent spans carry no white space of their own. */
  const tip = () => (el.querySelector('.tooltip')
    ? [...el.querySelectorAll('.tooltip .title, .tooltip .value, .tooltip .label')].map((n) => n.textContent!.trim()).join(' ') : null);
  const point = (type: string, x: number, pointerType = 'mouse') => {
    const event = new MouseEvent(type, { clientX: x, clientY: 5, bubbles: true });
    Object.defineProperty(event, 'pointerType', { value: pointerType });
    plot.dispatchEvent(event);
    fixture.detectChanges();
  };
  const press = (key: string) => {
    const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true });
    plot.dispatchEvent(event);
    fixture.detectChanges();
    return event.defaultPrevented;
  };
  const focus = (type: 'focus' | 'blur') => { plot.dispatchEvent(new FocusEvent(type)); fixture.detectChanges(); };
  return { fixture, el, plot, rects, num, centre, tip, point, press, focus };
}

describe('Skyline (v283 §3)', () => {
  beforeEach(() => TestBed.resetTestingModule());

  it('draws one column per ticker from a common zero line, gains up and losses down, thin samples faded', () => {
    const { rects, num } = render(FOUR);
    const r = rects();
    expect(r.map((e) => [e.classList.contains('pos'), e.classList.contains('neg'), e.classList.contains('faded')]))
      .toEqual([[true, false, false], [true, false, true], [false, true, false], [false, true, false]]);
    const zero = num(r[2], 'y');
    expect(num(r[3], 'y')).toBeCloseTo(zero);
    expect(num(r[0], 'y') + num(r[0], 'height')).toBeCloseTo(zero);
    expect(num(r[0], 'height') / num(r[3], 'height')).toBeCloseTo(14.5 / 9);
  });

  it('names its unit, ticks round values and names the first and the last ticker', () => {
    const { el } = render(FOUR);
    expect(el.querySelector('text.unit')!.textContent!.trim()).toBe('Total R');
    expect([...el.querySelectorAll('text.tick')].map((t) => t.textContent!.trim())).toEqual(['−5', '0', '5', '10']);
    expect([...el.querySelectorAll('text.name')].map((t) => t.textContent!.trim())).toEqual(['RKLB +14.5R', 'AMZN −9.0R']);
  });

  it.each([1, 2, 89, 400])('keeps %i columns apart and inside the chart', (count) => {
    const { el, rects, num } = render(Array.from({ length: count }, (_, i) => col(`T${i}`, count / 2 - i)));
    const width = Number(el.querySelector('svg')!.getAttribute('viewBox')!.split(' ')[2]);
    const r = rects();
    expect(r).toHaveLength(count);
    expect(num(r.at(-1)!, 'x') + num(r.at(-1)!, 'width')).toBeLessThanOrEqual(width);
    for (let i = 1; i < count; i += 1) {
      expect(num(r[i], 'x')).toBeGreaterThan(num(r[i - 1], 'x') + num(r[i - 1], 'width'));
    }
    expect(r.every((e) => num(e, 'width') > 0 && num(e, 'width') <= 12 && num(e, 'height') >= 1)).toBe(true);
  });

  it('reads the nearest column, not an exact hit', () => {
    const { point, centre, tip, el } = render(FOUR);
    expect(tip()).toBeNull();
    point('pointermove', centre(1) + 3);
    expect(tip()).toContain('NVDA');
    expect(tip()).toContain('+3.0R');
    expect(tip()).toContain('12 trades');
    expect(tip()).toContain('Few trades');
    point('pointermove', 9999);
    expect(tip()).toContain('AMZN');
    expect(el.querySelectorAll('rect.picked')).toHaveLength(1);
  });

  it('closes when the mouse leaves, and stays after a tap until the focus moves on', () => {
    const { point, centre, tip, focus } = render(FOUR);
    point('pointermove', centre(0));
    point('pointerleave', 0);
    expect(tip()).toBeNull();
    point('pointerdown', centre(2), 'touch');
    focus('focus');                                   // the tap also focuses the chart: it must not jump to the first
    point('pointerleave', 0, 'touch');
    expect(tip()).toContain('IBM');
    focus('blur');
    expect(tip()).toBeNull();
  });

  it('is one tab stop, walked with the arrow keys', () => {
    const { el, press, focus, tip } = render(FOUR);
    expect(el.querySelectorAll('[tabindex="0"]')).toHaveLength(1);
    focus('focus');
    expect(tip()).toContain('RKLB');
    expect(press('ArrowRight')).toBe(true);
    expect(tip()).toContain('NVDA');
    press('End');
    press('ArrowRight');
    expect(tip()).toContain('AMZN');
    press('Home');
    expect(tip()).toContain('RKLB');
    expect(press('Tab')).toBe(false);
    press('Escape');
    expect(tip()).toBeNull();
  });

  it('drops the pick when the data changes under it', () => {
    const { fixture, point, centre, tip } = render(FOUR);
    point('pointermove', centre(3));
    fixture.componentRef.setInput('columns', FOUR.slice(0, 2));
    fixture.detectChanges();
    expect(tip()).toBeNull();
  });

  it('gives screen readers every column as a table', () => {
    const { el } = render(FOUR);
    expect([...el.querySelectorAll<HTMLTableRowElement>('table.sr-only tbody tr')]
      .map((r) => [...r.cells].map((c) => c.textContent!.trim()).filter(Boolean).join(' ')))
      .toEqual(['RKLB +14.5R 30 trades', 'NVDA +3.0R 12 trades Few trades', 'IBM −1.0R 30 trades', 'AMZN −9.0R 41 trades']);
  });

  it('names a single ticker once, and copes with totals that are all zero or all losses', () => {
    expect(render([col('ONLY', 2)]).el.querySelectorAll('text.name')).toHaveLength(1);
    TestBed.resetTestingModule();
    expect(render([col('A', 0), col('B', 0)]).el.innerHTML).not.toContain('NaN');
    TestBed.resetTestingModule();
    const { el, rects } = render([col('A', -1), col('B', -4)]);
    expect(rects().every((r) => r.classList.contains('neg'))).toBe(true);
    expect(Number(el.querySelector('text.name')!.getAttribute('y'))).toBeGreaterThan(0);
  });

  it('draws nothing without columns', () => expect(render([]).el.querySelector('svg, table')).toBeNull());
});
```

- [ ] **Step 2: Run it to see it fail**

Run the Angular spec command for `ui/skyline`. Expected: a build error, no `./skyline`.

- [ ] **Step 3: Implement**

Geometry, all in chart units (1 unit = 1px, `chartWidth` with fallback 640):

| Piece | Rule |
|---|---|
| height | 250 under a width of 640, else 300; 34 kept free on top (unit text and the first name), 22 below (last name) |
| value axis | from `min(0, values)` to `max(0, values)`, both zero becomes 0 to 1; `lineChartTicks(lo, hi, 6)`; gutter `axisGutter(labels)`; a grid line per tick in `--border`, the zero line in `--border-strong` |
| columns | `step = (width − gutter − 4) / count`; column width `min(12, max(step * 0.6, step − 2))`, centred in its step; height at least 1; `--pos` from 0 up, `--neg` below; `faded` at opacity 0.45 |
| names | `key + ' ' + format(value)`: the first starts at its column's left edge, 6 above `max(value, 0)`; the last ends at its column's right edge, 15 below `min(value, 0)`; one name for one column. Widths from `axisGutter([text])`, then `fitLabels` with the first at priority 1, the last at 0 |

One `div.plot` (`position: relative`, `tabindex="0"`, `role="group"`, `touch-action: pan-y`, a `:focus-visible` ring)
holds the SVG, the tooltip and the table; the table is `.sr-only`. Its `aria-label` is
`label() + '. Arrow keys move between ' + columns().length + ' columns.'`; the SVG is `aria-hidden="true"`
and carries `[sbDrawIn]="'skyline:' + label()"`.

`picked` is a `linkedSignal` on `columns()` that falls back to null. `pointerdown` and `pointermove` pick
`nearestMark(centres, event.clientX − plot.getBoundingClientRect().left)`; `pointerleave` clears unless
`pointerType === 'touch'`; `focus` picks the first column only when nothing is picked; `blur` and Escape clear; other
keys go through `stepMark`, with `preventDefault()` only when it answers a number. The picked column has a
`rect.picked` behind it, one step wide and the plot's full height, in `color-mix(in oklab, var(--text) 8%, transparent)`.

Tooltip: `{ x: centre, y: y(value), title: key, rows: [{ value: format(value), label: unit }, { value: String(n), label: 'trades' }] }`
plus `{ value: '', label: detail }` when `detail` is not empty; `[hostWidth]="flipWidth(w())"`. A tooltip row never
wraps, so `detail` stays under about 24 characters. Say so in the interface's comment.

Gallery: after the scatter line, `<sb-skyline [columns]="skylineColumns" unit="Total R" label="Gallery skyline" />` with
five columns, one faded, two below zero.

- [ ] **Step 4: Run to see it pass**

Run the Angular spec command for `ui/skyline`, `ui/svg-colour`, `ui/type-gates`, `ui/motion-home` and
`workspaces/gallery/gallery`. Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/skyline.ts frontend/src/app/ui/skyline.component.scss frontend/src/app/ui/skyline.spec.ts frontend/src/app/ui/svg-colour.spec.ts frontend/src/app/workspaces/gallery/gallery.ts
git commit -m "feat(ui): skyline chart, one column per group (v283)"
```

### Task V283-20: `sb-scatter`: band, values below zero, nearest-point selection

**Model:** sonnet — optional additions to one chart; the default DOM must stay exactly as it is.

**Files:**
- Modify: `frontend/src/app/ui/scatter.ts`, `frontend/src/app/ui/scatter.component.scss`, `frontend/src/app/ui/scatter.spec.ts`
- Modify: `frontend/src/app/ui/svg-colour.spec.ts` (`SVG_PRIMITIVES` gains `'scatter'`, missing until now)
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts` (a second demo; the first line stays as it is)

**Interfaces:**
- Consumes: V283-18's `nearestMark`, `stepMark`, `fitLabels`, `flipWidth`; what `scatter.ts` imports today; `ChartTooltip`, `HoverState`.
- Produces (C4, used by V283-22):

```ts
export interface ScatterPoint {
  x: number; y: number; label?: string; tone?: 'pos' | 'neg' | 'muted';
  /** Tooltip lines, separated by a line break; each under about 24 characters. */
  detail?: string;
  /** Drawn larger, above the others, with its label beside it where there is room. */
  named?: boolean;
}
export interface ScatterBand { x: number; lo: number; hi: number }
readonly band = input<readonly ScatterBand[] | null>(null);   // ascending x
readonly signedY = input(false);      // the y axis reaches below zero and the plot is 320 high instead of 220
readonly selectable = input(false);   // nearest-point tooltip, one tab stop, arrow keys, a screen-reader list
```

Look: mockup `1-analytics-tabs.html`, `funnel(w)` at lines 184 to 187 (dots, band, names). The mockup estimates its band
in the browser and cuts the y axis off; here the band comes from the server and no point is moved to fit.

- [ ] **Step 1: Write the failing tests (append to `scatter.spec.ts`)**

Keep the existing tests and `render` untouched: they pin the default. Add `beforeEach(() => TestBed.resetTestingModule())`
to the new describe, and:

```ts
const BAND = [{ x: 1, lo: -1, hi: 3 }, { x: 10, lo: -0.4, hi: 0.8 }, { x: 40, lo: -0.1, hi: 0.5 }];
const POINTS: ScatterPoint[] = [
  { x: 40, y: 1.2, label: 'RKLB', tone: 'pos', named: true, detail: 'Average +1.20R\n40 trades' },
  { x: 10, y: 0.1, label: 'IBM', detail: 'Average +0.10R\n10 trades' },
  { x: 10, y: -0.9, label: 'AMZN', tone: 'neg', named: true, detail: 'Average −0.90R\n10 trades' },
];

function renderWith(inputs: Record<string, unknown>) {
  TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  const fixture = TestBed.createComponent(ScatterComponent);
  const all = { points: POINTS, xLabel: 'Trades with a known R', yLabel: 'Average R per trade', ...inputs };
  for (const [name, value] of Object.entries(all)) fixture.componentRef.setInput(name, value);
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  const num = (node: Element, name: string) => Number(node.getAttribute(name));
  const dot = (label: string) => el.querySelector(`circle.pt[data-label="${label}"]`)!;
  const tip = () => (el.querySelector('.tooltip')
    ? [...el.querySelectorAll('.tooltip .title, .tooltip .label')].map((n) => n.textContent!.trim()).join('|') : null);
  const send = (event: Event) => { el.querySelector('.plot')!.dispatchEvent(event); fixture.detectChanges(); return event.defaultPrevented; };
  const point = (type: string, x: number, y: number, pointerType = 'mouse') => {
    const event = new MouseEvent(type, { clientX: x, clientY: y, bubbles: true });
    Object.defineProperty(event, 'pointerType', { value: pointerType });
    send(event);
  };
  const press = (key: string) => send(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }));
  return { fixture, el, num, dot, tip, send, point, press };
}

describe('ScatterComponent band and selection (v283 §3)', () => {
  it('leaves the default chart as it was: no band, no tab stop, a title per point', () => {
    const { el } = renderWith({ points: [{ x: 1, y: 2, label: 'A' }] });
    expect(el.querySelector('path.band, .tooltip, .sr-only, [tabindex], circle[data-label], text.name')).toBeNull();
    expect(el.querySelector('svg')!.getAttribute('height')).toBe('220');
    expect(el.querySelector('circle.pt title')!.textContent).toBe('A');
    expect(el.querySelector('circle.pt')!.getAttribute('r')).toBe('4');
  });

  it('reaches below zero with a zero line, and keeps every point and the band inside', () => {
    const { el, num, dot } = renderWith({ signedY: true, band: BAND });
    const height = num(el.querySelector('svg')!, 'height');
    expect(height).toBe(320);
    const zero = num(el.querySelector('line.zero')!, 'y1');
    expect(num(dot('AMZN'), 'cy')).toBeGreaterThan(zero);
    expect(num(dot('IBM'), 'cy')).toBeLessThan(zero);
    const ys = [...el.querySelector('path.band')!.getAttribute('d')!.matchAll(/[ML][\d.]+ ([\d.]+)/g)].map((m) => Number(m[1]));
    expect(ys).toHaveLength(6);                                   // three counts, upper edge then lower edge back
    for (const y of [...ys, ...POINTS.map((p) => num(dot(p.label!), 'cy'))]) {
      expect(y).toBeGreaterThanOrEqual(0);
      expect(y).toBeLessThanOrEqual(height);
    }
    expect([...el.querySelectorAll('text.tick.y')].some((t) => t.textContent!.includes('−'))).toBe(true);
  });

  it('draws the band behind the points, and a one-count band as a visible line', () => {
    const { el } = renderWith({ signedY: true, band: BAND.slice(0, 1) });
    const band = el.querySelector('path.band')!;
    expect(band.getAttribute('d')).not.toContain('NaN');
    expect(band.compareDocumentPosition(el.querySelector('circle.pt')!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(componentCss('app/ui/scatter.ts')).toMatch(/\.band\s*\{[^}]*stroke-width:\s*2/);
  });

  it('draws named points last and larger, with their names inside the chart', () => {
    const { el, num } = renderWith({ signedY: true, band: BAND });
    expect([...el.querySelectorAll('circle.pt')].map((c) => [c.getAttribute('data-label'), num(c, 'r')]))
      .toEqual([['IBM', 4], ['RKLB', 5.5], ['AMZN', 5.5]]);
    const names = [...el.querySelectorAll('text.name')];
    expect(names.map((t) => t.textContent!.trim())).toEqual(['RKLB', 'AMZN']);
    expect(names[0].getAttribute('text-anchor')).toBe('end');     // RKLB sits at the right edge
  });

  it('drops the less extreme of two names that would overlap; its tooltip keeps it', () => {
    const twins = [{ x: 20, y: -0.5, label: 'NEAR', named: true }, { x: 20, y: -0.52, label: 'FAR', named: true }, { x: 40, y: 1 }];
    const { el, dot } = renderWith({ points: twins, signedY: true, selectable: true });
    expect([...el.querySelectorAll('text.name')].map((t) => t.textContent!.trim())).toEqual(['FAR']);
    expect(dot('NEAR')).not.toBeNull();
  });

  it('picks the nearest point, keeps it after a tap and clears it when the mouse leaves', () => {
    const { el, point, dot, num, tip } = renderWith({ signedY: true, band: BAND, selectable: true });
    point('pointermove', num(dot('IBM'), 'cx') + 9, num(dot('IBM'), 'cy') - 9);
    expect(tip()).toBe('IBM|Average +0.10R|10 trades');
    expect(el.querySelectorAll('circle.picked')).toHaveLength(1);
    point('pointerleave', 0, 0);
    expect(tip()).toBeNull();
    point('pointerdown', num(dot('AMZN'), 'cx'), num(dot('AMZN'), 'cy'), 'touch');
    point('pointerleave', 0, 0, 'touch');
    expect(tip()).toContain('AMZN');
  });

  it('is one tab stop, walked from left to right whatever the order of the points', () => {
    const { el, press, send, tip } = renderWith({ signedY: true, selectable: true });
    expect(el.querySelectorAll('[tabindex="0"]')).toHaveLength(1);
    send(new FocusEvent('focus'));
    const seen = [tip()!.split('|')[0]];
    for (const key of ['ArrowRight', 'ArrowRight', 'ArrowRight']) { expect(press(key)).toBe(true); seen.push(tip()!.split('|')[0]); }
    expect(seen).toEqual(['AMZN', 'IBM', 'RKLB', 'RKLB']);
    expect(press('Tab')).toBe(false);
    press('Escape');
    expect(tip()).toBeNull();
  });

  it('lists every point for screen readers and shows no second, native tooltip', () => {
    const { el } = renderWith({ signedY: true, selectable: true });
    expect([...el.querySelectorAll('ul.sr-only li')].map((li) => li.textContent!.trim()))
      .toEqual(['AMZN: Average −0.90R, 10 trades', 'IBM: Average +0.10R, 10 trades', 'RKLB: Average +1.20R, 40 trades']);
    expect(el.querySelector('circle title')).toBeNull();
  });
});
```

Import `componentCss` from `./testing/component-css`.

- [ ] **Step 2: Run it to see it fail**

Run the Angular spec command for `ui/scatter`.
Expected: the three old tests pass, the new ones fail (`band` is not an input).

- [ ] **Step 3: Implement**

- **Scale.** With `signedY`, height 320 and y from `min(0, points, band.lo)` to `max(0, points, band.hi)`, widened by 5% of the span on each side that is not zero; both zero becomes −1 to 1; `lineChartTicks(lo, hi, 6)`; a `line.zero` in `--border-strong`. Without it, today's `0` to `max(1, y)` and 220. x stays `0` to `max(1, points)`, and the band's last x when there is a band.
- **Band.** One `path.band`, drawn first: `M` and `L` with `x y` pairs (one space, two decimals at most), the `hi` edge left to right, then `lo` right to left, closed. `fill` and `stroke` both `color-mix(in oklab, var(--text) 8%, transparent)`, `stroke-width: 2`, so a band of one count is still a line. No colour that means gain or loss.
- **Points.** Order: unnamed, then named, each in input order; `r` 5.5 for named. `data-label` is set only when `signedY()` or `selectable()` is on, so the default DOM is unchanged; `<title>` only when not `selectable()`.
- **Names.** Text starts at cx + 9, or ends at cx − 9 when it would pass `w − 20`; baseline cy − 7 for a value of zero or more, cy + 15 below zero, kept within the plot. `fitLabels` with that y, height 14, `priority: Math.abs(y)`, and the box from the gutter to `w`.
- **Selection.** The `.plot` div gets `tabindex`, `role="group"` and `aria-label` (`yLabel + ' against ' + xLabel + '. Arrow keys move between ' + n + ' points.'`) through bindings that are null unless `selectable()`; every handler returns at once when it is off. Marks are sorted by x, then y. The rules for hover, tap, focus, blur, Escape and arrows, `touch-action: pan-y` and the `linkedSignal` that drops the pick on new points are those of `ui/skyline.ts` (V283-19): `nearestMark` takes both coordinates here. `circle.picked` is a ring (`r` 9, no fill, `--text`).
- **Tooltip.** `title: label ?? ''`, one row per line of `detail` as `{ value: '', label: line }`; without a `detail`, one row with `fixed(y, 2)` and `xLabel`. `[hostWidth]="flipWidth(w())"`. The `ul.sr-only` shows `label: ` and the same lines joined by `, `.

Keep each function under complexity 15: the scale, the names and the selection are separate computeds.

Gallery: after the first scatter line, a second with three points, a three-step `band`, `[signedY]="true"`,
`[selectable]="true"`, `xLabel="Trades"`, `yLabel="Average R per trade"`.

- [ ] **Step 4: Run to see it pass**

Run the Angular spec command for `ui/scatter`, `ui/skyline`, `ui/svg-colour`, `ui/type-gates`, `ui/title-usage` and
`workspaces/gallery/gallery`. Expected: PASS, the three old scatter tests unedited.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/scatter.ts frontend/src/app/ui/scatter.component.scss frontend/src/app/ui/scatter.spec.ts frontend/src/app/ui/svg-colour.spec.ts frontend/src/app/workspaces/gallery/gallery.ts
git commit -m "feat(ui): scatter draws a band, values below zero and a nearest-point readout (v283)"
```

### Task V283-21: Tickers tab: sentence, skyline, best and worst boards

**Model:** sonnet — composition of finished parts; the wording and the small-book cases are pinned by the tests.

**Files:**
- Modify: `frontend/src/app/workspaces/analytics/tabs/tickers.ts`, `tickers.component.scss`, `tickers.spec.ts` (all from V283-15)
- Create: `frontend/src/app/workspaces/analytics/tabs/ticker-board.ts`, `ticker-board.component.scss`, `ticker-board.spec.ts`
- Create: `frontend/src/app/workspaces/analytics/tabs/tickers.fixture.ts` (test data for this task and V283-22)
- Modify: `frontend/src/app/ui/headings.spec.ts` (`HEADINGS` gains the sentence)

**Interfaces:**
- Consumes: `TickersTab` as V283-15 leaves it (one `sb-async` fed by `asyncInputs`, `store.tickers()`, `store.tickersError()`, `store.activeFilterCount()`, `store.reload('tickers')`); `AnalyticsTickers`, `TickerRow` (V283-13); `<sb-caveat-line>` (V283-18); `<sb-skyline>`, `SkylineColumn` (V283-19); `sb-sparkline` (`points`, `label`), `sb-row-link` (`link`), `sb-panel`, `sb-panel-header` (`title`, `hint`); v278 B2.
- Produces: in `tickers.ts` `tickerSentence(body: AnalyticsTickers): string`, `boards(rows: readonly TickerRow[]): { best: TickerRow[]; worst: TickerRow[] }`, `boardNote(side: 'best' | 'worst', rows: readonly TickerRow[]): string`; `<sb-ticker-board [rows] label>` (class `TickerBoard`); the grid `.panels.sb-grid-12`, to which V283-22 appends two panels; `tickerRow`, `tickersBody` in the fixture.

Look: mockup `1-analytics-tabs.html`, `tickers=function()` at lines 188 to 193 and `spark` / `board` at 182 to 183. The mockup's
advice line at the bottom is replaced by the caveat under the sentence and the sub-line of V283-22.

- [ ] **Step 1: Gate (B2)**

Run: `git grep -n "sb-span-12\|sb-prose" frontend/src/styles.scss`
Expected: both names. Otherwise stop `BLOCKED:` with the output.

- [ ] **Step 2: Write the fixture (`tickers.fixture.ts`)**

```ts
/** One ticker; `n` decides the evidence as the server does. Pass `null` for a ticker with no computable R. */
export function tickerRow(ticker: string, total_r: number | null, n = 24, over: Partial<TickerRow> = {}): TickerRow {
  const known = total_r !== null;
  return {
    ticker, n, n_r: known ? n : 0, wins: Math.ceil(n / 2), losses: Math.floor(n / 2), total_r, total_pnl: 999.5,
    avg_r: known ? total_r / n : null, win_rate: 50, long_r: total_r, short_r: null, last_close: '2026-12-30',
    evidence: n < 5 ? 'very_few' : n < 20 ? 'few' : 'enough', outside: null,
    cum: known ? [['2026-12-01', total_r / 2], ['2026-12-30', total_r]] : [], ...over,
  };
}

/** A body whose summary follows index S3: the best and the worst five, or the two halves of a small book. */
export function tickersBody(rows: TickerRow[], over: Partial<AnalyticsTickers> = {}): AnalyticsTickers {
  const totals = rows.flatMap((r) => (r.total_r === null ? [] : [r.total_r]));
  const sum = (values: number[]) => (values.length ? values.reduce((a, b) => a + b, 0) : null);
  const worst = Math.min(5, Math.floor(totals.length / 2));
  return {
    rows, luck: null, n: rows.reduce((a, r) => a + r.n, 0),
    scope: { from: null, to: null, ledger: 'main', strategy: null, horizon: null, direction: null },
    summary: {
      ahead: totals.filter((v) => v > 0).length, tickers: rows.length,
      best5_r: sum(totals.slice(0, Math.min(5, Math.ceil(totals.length / 2)))), worst5_r: sum(worst ? totals.slice(-worst) : []),
    },
    ...over,
  };
}

/** `count` tickers T00, T01, … one R apart, half of them ahead. */
export const tickerRows = (count: number): TickerRow[] =>
  Array.from({ length: count }, (_, i) => tickerRow(`T${String(i).padStart(2, '0')}`, count / 2 - i - 0.5));
```

- [ ] **Step 3: Write the failing tests**

`ticker-board.spec.ts` (providers: zoneless, `provideRouter([])`; `render(rows)` sets `rows` and `label`):

```ts
it('shows the ticker, its running total, total R, average R and trades', () => {
  const el = render([tickerRow('RKLB', 14.4, 24), tickerRow('IBM', -3, 12)]);
  const cells = [...el.querySelectorAll('tbody tr')].map((r) => [...r.children].map((c) => c.textContent!.trim()));
  expect(cells[0]).toEqual(['RKLB', '', '+14.4', '+0.60', '24']);
  expect(cells[1].slice(0, 4)).toEqual(['IBM', '', '−3.0', '−0.25']);
  expect([...el.querySelectorAll('thead th')].map((th) => th.textContent!.trim()))
    .toEqual(['Ticker', 'Running total', 'Total R', 'Average R', 'Trades']);
  expect(el.querySelector('caption')!.textContent).toContain('Best tickers');
});
it('marks a ticker under 20 trades in words, and only that one', () => {
  const el = render([tickerRow('A', 3, 20), tickerRow('B', 2, 19), tickerRow('C', 1, 1)]);
  expect([...el.querySelectorAll('tbody tr')].map((r) => r.querySelector('.few')?.textContent?.trim() ?? null))
    .toEqual([null, 'Few trades', 'Few trades']);
});
it('opens the ticker page', () => {
  expect(render([tickerRow('BRK-B', 1)]).querySelector('tbody a')!.getAttribute('href')).toBe('/watchlist/BRK-B');
});
it('starts each running total at zero, so one trade is a step and the line has the colour of the total', () => {
  const el = render([tickerRow('ONE', -1, 1, { cum: [['2026-12-30', -1]] })]);
  expect(el.querySelector('sb-sparkline path')!.classList.contains('neg')).toBe(true);
  expect(el.querySelector('sb-sparkline svg')!.getAttribute('aria-label')).toContain('ONE running total');
});
it('has rows as tall as a touch target', () => {
  expect(componentCss('app/workspaces/analytics/tabs/ticker-board.ts')).toMatch(/height:\s*var\(--row-h\)/);
});
```

`tickers.spec.ts`: keep V283-15's caveat, skeleton, Retry and empty-filter tests; add `provideRouter([])` to `render`. Delete
the interim test and the `INTERIM_NOTE` import. In 'keeps the last body on screen…' use
`tickersBody([tickerRow('AAPL', 2)])` and expect `The only ticker here, AAPL, added 2.0R.`. Add:

```ts
describe('the sentence (v283 §3)', () => {
  it.each([
    ['a full book', tickersBody(tickerRows(20)), '10 of 20 tickers were ahead. The best five added 37.5R; the worst five cost 37.5R.'],
    ['a small one, never counting a ticker twice', tickersBody([tickerRow('A', 4), tickerRow('B', -1), tickerRow('C', -2)]),
      '1 of 3 tickers was ahead. The best two added 3.0R; the worst one cost 2.0R.'],
    ['only winners', tickersBody([tickerRow('A', 4), tickerRow('B', 1)]), '2 of 2 tickers were ahead. The best one added 4.0R; the worst one added 1.0R.'],
    ['only losers', tickersBody([tickerRow('A', -1), tickerRow('B', -4)]), '0 of 2 tickers were ahead. The best one cost 1.0R; the worst one cost 4.0R.'],
    ['a side that rounds to nothing', tickersBody([tickerRow('A', 4), tickerRow('B', 0.04)]), '2 of 2 tickers were ahead. The best one added 4.0R; the worst one came out even.'],
    ['one ticker', tickersBody([tickerRow('A', -4)]), 'The only ticker here, A, cost 4.0R.'],
    ['one known R among two', tickersBody([tickerRow('A', 4), tickerRow('OLD', null)]), '1 of 2 tickers was ahead. The best one added 4.0R.'],
    ['no known R', tickersBody([tickerRow('OLD', null)]), 'No closed trade here has a known R, so the tickers cannot be ranked.'],
  ] as const)('%s', (_, body, text) => expect(tickerSentence(body)).toBe(text));
});

describe('the boards (v283 §3)', () => {
  const names = (rows: TickerRow[]) => rows.map((r) => r.ticker);
  it.each([[1, 1, 0], [2, 1, 1], [3, 2, 1], [15, 8, 7], [16, 8, 8], [40, 8, 8]])(
    'split %i tickers into %i and %i, with no ticker on both', (count, best, worst) => {
      const b = boards(tickerRows(count));
      expect([b.best.length, b.worst.length]).toEqual([best, worst]);
      expect(new Set([...names(b.best), ...names(b.worst)]).size).toBe(best + worst);
    });
  it('start with the best and with the worst, and leave out a ticker without a known R', () => {
    const b = boards([...tickerRows(20), tickerRow('OLD', null)]);
    expect([b.best[0].ticker, b.worst[0].ticker, b.worst[1].ticker]).toEqual(['T00', 'T19', 'T18']);
    expect(names([...b.best, ...b.worst])).not.toContain('OLD');
  });
  it('say so when a side is one-sided', () => {
    const won = [tickerRow('A', 4), tickerRow('B', 1)], lost = [tickerRow('A', -1)];
    expect(boardNote('best', won)).toBe('Highest total R first.');
    expect(boardNote('best', lost)).toBe('Highest total R first. None of them was ahead.');
    expect(boardNote('worst', won)).toBe('Lowest total R first. All of them were ahead.');
    expect(boardNote('worst', lost)).toBe('Lowest total R first.');
  });
});

describe('TickersTab content (v283 §3)', () => {
  const show = (rows: TickerRow[]) => render(stub({ tickers: signal(tickersBody(rows)) })).el;

  it('reads from the sentence to the caveat, the skyline and the two boards', () => {
    const el = show(tickerRows(20));
    const order = ['h2.sentence', 'sb-caveat-line', '.lead sb-skyline', 'sb-ticker-board'].map((s) => el.querySelector(s)!);
    for (let i = 1; i < order.length; i += 1) {
      expect(order[i - 1].compareDocumentPosition(order[i]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    }
    expect([...el.querySelectorAll('.panels.sb-grid-12 > *')].slice(0, 3).map((c) => [...c.classList].find((k) => k.startsWith('sb-span-'))))
      .toEqual(['sb-span-12', 'sb-span-6', 'sb-span-6']);
    expect(el.querySelector('.lead')!.closest('sb-panel')).toBeNull();          // the lead stands on the page ground
  });
  it('says what fading means only when a column is faded, and where a ticker without an R went', () => {
    expect(show(tickerRows(20)).querySelector('.lead .note')!.textContent!.trim()).toBe('Total R of each ticker, best to worst.');
    TestBed.resetTestingModule();
    expect(show([tickerRow('A', 3, 4), tickerRow('B', 1), tickerRow('OLD', null)]).querySelector('.lead .note')!.textContent!.trim())
      .toBe('Total R of each ticker, best to worst. Faded columns have fewer than 20 trades. 1 ticker without a known R is not drawn.');
  });
  it('shows one ticker once, and says why the second board is empty', () => {
    const el = show([tickerRow('ONLY', 2)]);
    expect([...el.querySelectorAll('sb-ticker-board tbody a')].filter((a) => a.textContent!.trim() === 'ONLY')).toHaveLength(1);
    expect(el.textContent).toContain('There is only one ticker here, so there is no second list.');
  });
  it('reads in R only, never as advice, and carries the caveat in both hints', () => {
    const { fixture, el } = render(stub({ tickers: signal(tickersBody(tickerRows(20))) }));
    expect(el.textContent).not.toMatch(/[$€£]|999/);
    expect(el.textContent).not.toMatch(/\b(buy|sell|avoid|should|recommend|drop|favou?r|proven|best to trade)\b/i);
    for (const title of ['Best tickers', 'Worst tickers']) expect(hintText(fixture, `${title} definition`)).toContain(PERFORMANCE_CAVEAT);
  });
  it('has lost the interim sentence of V283-15', () => {
    expect(readFileSync(join(process.cwd(), 'src/app/workspaces/analytics/tabs/tickers.ts'), 'utf8')).not.toMatch(/INTERIM_NOTE|not built yet/);
  });
});
```

Copy `hintText` from `tabs/edge.spec.ts`. In `headings.spec.ts` add, in file order,
`['app/workspaces/analytics/tabs/tickers.component.scss', '.sentence']`.

- [ ] **Step 4: Run them to see them fail**

Run the Angular spec command for `workspaces/analytics/tabs/ticker-board` and `workspaces/analytics/tabs/tickers`.
Expected: a build error, no `./ticker-board`.

- [ ] **Step 5: Implement**

**`ticker-board.ts`**: `OnPush`, `rows = input.required<readonly TickerRow[]>()`, `label = input.required<string>()`. A real
`<table>` with an `.sr-only` caption and five columns, the first a `th scope="row"` holding
`<sb-row-link [link]="['/watchlist', row.ticker]">`. Figures: `signed(total_r, 1)`, `signed(avg_r, 2)`, count, in `.num`,
right-aligned; totals coloured by sign. The line is `<sb-sparkline [points]="[0, …cum totals]" [label]="row.ticker + ' running total'" />`.
`<span class="few">Few trades</span>` sits under the count in muted `--text-micro`. `td, tbody th { height: var(--row-h); }`.
`table-layout: fixed`, width 100%: at 390 the line column takes what the four others leave (about 70px), and nothing scrolls.

**`tickers.ts`**: delete `INTERIM_NOTE`, its template lines, `p.caveat` and its SCSS rule. Template order: the sentence in
`<h2 class="sentence">` when the body has rows; `<sb-caveat-line />` in every state; the `sb-async` of V283-15, now around
`<div class="panels sb-grid-12">` with `<section class="lead sb-span-12">` (a `p.note`, the skyline) and two
`<sb-panel class="sb-span-6">` (header, `p.note` from `boardNote`, board or the one-ticker text).

- Sentence: "best" and "worst" counts are `min(5, ceil(k / 2))` and `min(5, floor(k / 2))` of the `k` rows with an R, in words (one to five); the sums are `summary.best5_r` and `worst5_r`, with `fixed(Math.abs(v), 1)`. Positive reads "added", negative "cost", a printed 0.0 "came out even". The verb is "was" for one, else "were".
- Boards: `min(8, ceil(k / 2))` first rows, `min(8, floor(k / 2))` last rows reversed. The server's order is kept.
- Skyline: rows with an R; `faded: evidence !== 'enough'`; `detail: 'Average ' + signed(avg_r, 2) + 'R'`; `unit="Total R"`; `label="Total R of every ticker, best to worst"`; `format` `signed(v, 1) + 'R'`.
- Hints: "Closed trades in the filters above, by ticker. The small line is the running total by closing day." plus `PERFORMANCE_CAVEAT`.
- SCSS: `.sentence` at `--text-title`, weight 600, `letter-spacing: -0.02em`, margin 0 0 `--space-6`; `.note` muted, `--text-table`.

- [ ] **Step 6: Run to see it pass**

Run the Angular spec command for `workspaces/analytics/tabs/ticker-board`, `workspaces/analytics/tabs/tickers`,
`workspaces/analytics/analytics`, `workspaces/analytics/analytics.links`, `ui/headings`, `ui/type-gates` and
`ui/async-coverage`, then the spec type check. Expected: PASS and no output.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/workspaces/analytics/tabs/tickers.ts frontend/src/app/workspaces/analytics/tabs/tickers.component.scss frontend/src/app/workspaces/analytics/tabs/tickers.spec.ts frontend/src/app/workspaces/analytics/tabs/tickers.fixture.ts frontend/src/app/workspaces/analytics/tabs/ticker-board.ts frontend/src/app/workspaces/analytics/tabs/ticker-board.component.scss frontend/src/app/workspaces/analytics/tabs/ticker-board.spec.ts frontend/src/app/ui/headings.spec.ts
git commit -m "feat(analytics): Tickers tab with skyline and best and worst boards (v283)"
```

### Task V283-22: Tickers tab: Skill or luck, All tickers table

**Model:** sonnet — two panels on existing components; the luck wording and null-safe sorting are pinned by the tests.

**Files:**
- Modify: `frontend/src/app/workspaces/analytics/tabs/tickers.ts`, `frontend/src/app/workspaces/analytics/tabs/tickers.component.scss`, `frontend/src/app/workspaces/analytics/tabs/tickers.spec.ts`
- Modify: `frontend/src/app/workspaces/analytics/analytics.columns.ts`, `frontend/src/app/workspaces/analytics/analytics.columns.spec.ts`

**Interfaces:**
- Consumes: the grid and the fixture of V283-21 (`tickerRow`, `tickersBody`, `tickerRows`); `<sb-scatter>` with `band`, `signedY`, `selectable`, `ScatterPoint.detail` / `named` (V283-20); `EvidenceLevel`, `AnalyticsTickers.luck` (V283-13); `sb-data-table` (`rows`, `columns`, `visible`, `rowKey`, `sort`, `sortChange`, `clientPaging`, `fillPage`, `detailLink`); v278 B2.
- Produces, in `analytics.columns.ts`:

```ts
export const EVIDENCE_LABELS: Readonly<Record<EvidenceLevel, string>>;    // also read by V283-40 and V283-42's ranking rows
export function tickerColumns(): ColumnDef<TickerRow>[];
/** A copy in the order of `sort`; a null is last in both directions, ties keep the order they came in. */
export function sortTickerRows(rows: readonly TickerRow[], sort: SortSpec | null): TickerRow[];
```

  and, in `tickers.ts`, `luckNote(body: AnalyticsTickers): string` and `luckPoints(rows: readonly TickerRow[]): ScatterPoint[]`.

Look: mockup `1-analytics-tabs.html`, `funnel(w)` at lines 184 to 187 and `table()` at 77 to 79. **The mockup's sentence is
not used**: it says "about 4 … should fall outside by chance"; the spec says "at least", because trades in one week move
together and the true count is higher.

- [ ] **Step 1: Gate (B2)**

Run: `git grep -n "sb-span-12\|sb-prose" frontend/src/styles.scss`
Expected: both names. Otherwise stop `BLOCKED:` with the output.

- [ ] **Step 2: Write the failing column tests (`analytics.columns.spec.ts`)**

```ts
describe('the All tickers table (v283 §3)', () => {
  const value = (key: string, row: TickerRow) => tickerColumns().find((c) => c.key === key)!.value!(row);

  it('has the nine columns of the spec, each sortable', () => {
    expect(tickerColumns().map((c) => [c.key, c.header])).toEqual([
      ['ticker', 'Ticker'], ['total_r', 'Total R'], ['avg_r', 'Average R'], ['win_rate', 'Win rate'], ['n', 'Trades'],
      ['long_r', 'Long R'], ['short_r', 'Short R'], ['last_close', 'Last close'], ['evidence', 'Evidence']]);
    expect(tickerColumns().every((c) => c.sortable === true)).toBe(true);
  });
  it('puts ticker, total R and trades on the first phone line', () => {
    const line = (n: 1 | 2) => tickerColumns().filter((c) => c.compact?.line === n)
      .sort((a, b) => a.compact!.order - b.compact!.order).map((c) => c.key);
    expect([line(1), line(2)]).toEqual([['ticker', 'total_r', 'n'], ['avg_r', 'evidence']]);
  });
  it('words the evidence, and shows thin averages rather than hiding them', () => {
    expect([4, 5, 19, 20].map((n) => value('evidence', tickerRow('A', 1, n))))
      .toEqual(['Very few trades', 'Few trades', 'Few trades', '20 or more']);
    expect(value('avg_r', tickerRow('A', 3, 4))).toBe('+0.75');
    expect(value('win_rate', tickerRow('A', 3, 4))).toBe('50.0%');
  });
  it('never shows an unknown figure as zero, and keeps the day of the last close', () => {
    const old = tickerRow('OLD', null, 3, { win_rate: null, last_close: null });
    for (const key of ['total_r', 'avg_r', 'win_rate', 'long_r', 'short_r', 'last_close']) expect(value(key, old)).toBe(ABSENT);
    expect(value('last_close', tickerRow('A', 1))).toBe(date('2026-12-30T12:00:00'));     // no time zone shifts it
  });

  const rows = [tickerRow('B', 3, 24), tickerRow('A', 1, 4, { win_rate: 80 }), tickerRow('C', null, 9, { win_rate: null })];
  const order = (key: string, direction: 'asc' | 'desc') => sortTickerRows(rows, { key, direction }).map((r) => r.ticker).join('');
  it.each([
    ['ticker', 'ABC', 'CBA'], ['total_r', 'ABC', 'BAC'], ['avg_r', 'BAC', 'ABC'], ['win_rate', 'BAC', 'ABC'],
    ['n', 'ACB', 'BCA'], ['evidence', 'ACB', 'BCA'], ['short_r', 'BAC', 'BAC'],
  ])('sorts by %s, unknown last both ways', (key, asc, desc) => expect([order(key, 'asc'), order(key, 'desc')]).toEqual([asc, desc]));
  it('has an order for every column, and copies the rows', () => {
    for (const { key } of tickerColumns()) expect(order(key, 'asc')).toHaveLength(3);
    expect(sortTickerRows(rows, null)).toEqual(rows);
    expect(sortTickerRows(rows, null)).not.toBe(rows);
  });
});
```

- [ ] **Step 3: Write the failing tab tests (`tickers.spec.ts`)**

```ts
const LUCK = { band: [{ n: 1, lo: -1, hi: 3 }, { n: 24, lo: -0.3, hi: 0.6 }], outside_n: 3, chance_n: 3.84 };
const OUT = [tickerRow('RKLB', 24, 24, { outside: 'above' }), tickerRow('NVDA', 2, 24), tickerRow('SLOW', 1, 24, { outside: 'below' }),
  tickerRow('IBM', -24, 24, { outside: 'below' }), tickerRow('OLD', null)];

describe('Skill or luck? (v283 §3, §6)', () => {
  it('says how many fell outside, at least how many would by chance, and that one record proves nothing', () => {
    expect(luckNote(tickersBody(OUT, { luck: LUCK }))).toBe(
      'Each dot is a ticker. The band is where 95 of 100 averages would land by luck alone if every ticker were equally good. '
      + '3 of 4 tickers fell outside it; at least 3.8 would by chance. The true chance count is higher, because trades in the '
      + 'same week move together. One ticker\'s record alone is no reason to drop or favour it.');
    expect(luckNote(tickersBody(OUT, { luck: { ...LUCK, outside_n: 1 } }))).toContain('1 of 4 tickers fell outside it;');
  });
  it('plots average R against the trades with a known R, naming and colouring only those outside', () => {
    const points = luckPoints([...OUT, tickerRow('PART', 2, 9, { n_r: 8, avg_r: 0.25 })]);
    expect(points.map((p) => [p.label, p.x, p.y, p.named, p.tone])).toEqual([
      ['RKLB', 24, 1, true, 'pos'], ['NVDA', 24, 2 / 24, false, 'muted'], ['SLOW', 24, 1 / 24, true, 'pos'],
      ['IBM', 24, -1, true, 'neg'], ['PART', 8, 0.25, false, 'muted']]);
    expect(points[0].detail).toBe('Average +1.00R\n24 trades\nTotal +24.0R\nAbove the band');
    expect(points[1].detail).toBe('Average +0.08R\n24 trades\nTotal +2.0R');
    expect(points.every((p) => p.detail!.split('\n').every((line) => line.length <= 24))).toBe(true);
  });
  it('draws the band and the note', () => {
    const { fixture, el } = render(stub({ tickers: signal(tickersBody(OUT, { luck: LUCK })) }));
    expect(el.querySelectorAll('sb-scatter circle.pt')).toHaveLength(4);
    expect(el.querySelector('sb-scatter path.band')).not.toBeNull();
    expect([...el.querySelectorAll('sb-scatter text.unit')].map((t) => t.textContent!.trim()))
      .toEqual(['Average R per trade', 'Trades with a known R']);
    expect(el.querySelector('.luck')!.textContent).toContain('at least 3.8 would by chance');
    expect(hintText(fixture, 'Skill or luck? definition')).toContain(PERFORMANCE_CAVEAT);
  });
  it('compares nothing with itself: one ticker has no chart and no claim about chance', () => {
    const { el } = render(stub({ tickers: signal(tickersBody([tickerRow('ONLY', 2)])) }));
    expect(el.querySelector('sb-scatter')).toBeNull();
    expect(el.querySelector('.luck')!.textContent).toContain('This needs at least two tickers with a known R.');
    expect(el.textContent).not.toMatch(/by chance|drop or favour/);
  });
});

describe('All tickers (v283 §3)', () => {
  const firstCells = (el: HTMLElement) => [...el.querySelectorAll('sb-data-table tbody tr.row')].map((r) => r.querySelector('td')!.textContent!.trim());

  it('lists every ticker behind the normal pager, also one without a known R, and links each to its page', () => {
    const { el } = render(stub({ tickers: signal(tickersBody([...tickerRows(30), tickerRow('OLD', null)])) }));
    expect(firstCells(el)).toHaveLength(10);
    expect(el.querySelector('sb-data-table sb-pagination')!.textContent).toContain('31');
    expect(el.querySelector('sb-data-table tbody a')!.getAttribute('href')).toBe('/watchlist/T00');
  });
  it('starts at total R and re-sorts from a column header', () => {
    const { fixture, el } = render(stub({ tickers: signal(tickersBody(tickerRows(6))) }));
    expect(firstCells(el)[0]).toBe('T00');
    const header = [...el.querySelectorAll<HTMLButtonElement>('sb-data-table button.sort')].find((b) => b.textContent!.includes('Ticker'))!;
    header.click();
    fixture.detectChanges();
    const once = firstCells(el)[0];
    header.click();
    fixture.detectChanges();
    expect(new Set([once, firstCells(el)[0]])).toEqual(new Set(['T00', 'T05']));
  });
  it('closes the grid: five blocks, the last two across the full width', () => {
    const { el } = render(stub({ tickers: signal(tickersBody(tickerRows(20))) }));
    expect([...el.querySelectorAll('.panels.sb-grid-12 > *')].map((c) => [...c.classList].find((k) => k.startsWith('sb-span-'))))
      .toEqual(['sb-span-12', 'sb-span-6', 'sb-span-6', 'sb-span-12', 'sb-span-12']);
  });
});
```

`render` needs `{ provide: ViewportService, useValue: viewportStub('lg', { finePointer: true }) }` for the table and its
desktop page size of 10. If `sb-data-table` asks for more, copy the providers of `tabs/attribution.spec.ts`.

- [ ] **Step 4: Run them to see them fail**

Run the Angular spec command for `workspaces/analytics/analytics.columns` and `workspaces/analytics/tabs/tickers`.
Expected: a build error, no exported member `tickerColumns`.

- [ ] **Step 5: Implement**

**`analytics.columns.ts`**: labels as tested. Formats: `signed(v, 1)` for the three totals, `signed(v, 2)` for the
average, `rate` for the win rate, `count` for trades, and `date(last_close + 'T12:00:00')` for the day, because a bare date
is read as midnight UTC and shows the day before west of it. All figures are `numeric`. No `inlineFrom`: a column below
its floor leaves the header row and could not be sorted there; between 640 and 1023 the table scrolls in its own box.
`sortTickerRows` reads a record of one value function per column key (`evidence` by `n`, `ticker` by `localeCompare`)
and is stable.

**`tickers.ts`**, after the boards:

```html
<sb-panel class="sb-span-12 luck">
  <sb-panel-header title="Skill or luck?" [hint]="luckHint" />
  @if (body.luck; as luck) {
    <p class="note sb-prose">{{ luckText() }}</p>
    <sb-scatter [points]="luckDots()" [band]="luckBand()" [signedY]="true" [selectable]="true"
                xLabel="Trades with a known R" yLabel="Average R per trade" />
  } @else { <p class="note">This needs at least two tickers with a known R.</p> }
</sb-panel>
<sb-panel class="sb-span-12">
  <sb-panel-header title="All tickers" [hint]="tableHint" />
  <sb-data-table [rows]="sortedRows()" [columns]="columns()" [visible]="visible" [rowKey]="rowKey" [sort]="sort()"
                 (sortChange)="sort.set($event)" clientPaging="analytics-tickers" [fillPage]="false" [detailLink]="tickerLink" />
</sb-panel>
```

- `luckPoints`: rows with `n_r > 0`, `x: n_r`, `y: avg_r`. `named` is `outside !== null`. The tone of a named dot is the **sign of its average**, not the side of the band: `--pos` and `--neg` mean gain and loss, and a ticker can sit below the band with a small gain. The last detail line, "Above the band" or "Below the band", names the side. The band maps `n` to `x`.
- `luckNote`: the total is the rows with `n_r > 0`; `chance_n` is printed with one decimal (`fixed(v, 1)`), never rounded to a whole number: "at least 4" for 3.84 would claim too much.
- `luckHint`: "The band comes from 10,000 random draws from the same trades for each trade count. It treats trades as independent." plus the caveat. `tableHint`: "Average R and win rate are shown for every ticker. Under 20 trades they say little." plus the caveat.
- `sort` starts at `{ key: 'total_r', direction: 'desc' }`, a component signal. The ticker cell is an `ng-template` with `sb-row-link` to `['/watchlist', row.ticker]`, attached by key as `watchlist.ts` does; `tickerLink` gives the phone drawer `{ commands: ['/watchlist', row.ticker], label: 'Open ticker →' }`.

- [ ] **Step 6: Run to see it pass**

Run the Angular spec command for `workspaces/analytics/analytics.columns`, `workspaces/analytics/tabs/tickers`,
`workspaces/analytics/analytics`, `workspaces/analytics/analytics.links` and `ui/type-gates`, then the spec type check.
Expected: PASS and no output. V283-21's no-advice test stays as it is: its book has no `luck`, so the one allowed
sentence with "drop or favour" is not on screen there.

- [ ] **Step 7: Look at it**

With the local instance of V283-1 rebuilt (`npm --prefix frontend run build`, `python admin_ui.py`):

```bash
node frontend/scripts/browse.mjs shots --base http://localhost:1234 --out logs/v283-tickers \
  --path "/insights/analytics?tab=tickers" --widths 1440,768,390
```

Open the three images. Check: the skyline fits without a scrollbar, no name covers another, the boards' five columns are
readable at 390, and phone rows of the table show ticker, total R and trades on line 1. Each `.txt` starts with
`page-scroll-x: 0`. Fix what is wrong in this task; a fault inside the skyline or the scatter is fixed there, with a test.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/app/workspaces/analytics/tabs/tickers.ts frontend/src/app/workspaces/analytics/tabs/tickers.component.scss frontend/src/app/workspaces/analytics/tabs/tickers.spec.ts frontend/src/app/workspaces/analytics/analytics.columns.ts frontend/src/app/workspaces/analytics/analytics.columns.spec.ts
git commit -m "feat(analytics): luck band and the full ticker table (v283)"
```

### Task V283-23: Release 1 check

**Model:** sonnet — runs the release gate and judges each finding against the task that owns it; no page code changes here.

**Files:**
- Modify: `docs/claude/ui-design.md` (one rule, Step 6); `AGENTS.md` only if it mirrors that bullet
- Modify: `frontend/scripts/layout-audit.allow.json` only for a browser-native part, with reason and date
- Output, git-ignored: `logs/v283-release1/`, `logs/v252-shots/v283-release1/`; the verdict in the task report and in `.superpowers/sdd/progress.md` of the main checkout

**Interfaces:**
- Consumes: V283-1 (label `v283-before`, the local instance recipe); V283-17 (eleven Analytics audit routes, `PRIMARY_TOP_BUDGET.views`, the tickers fixture); V283-5 (`analytics.tickers` prebuilt); the index's **Release checks** and **Where each old panel goes**.
- Produces: the release 1 verdict. Steps 1 to 7 are the implementer's. **Step 8 is the controller's**: merge, push, deploy and the production look follow the repository's normal release practice; the implementer does none of them.

A finding on a page is never fixed or allow-listed here. Stop `BLOCKED:` with route, width, theme, check, selector and
the owning task, so the controller re-opens it:

| Where | Owner |
|---|---|
| tab row, view switch, filter bar, page top | V283-15, V283-16 |
| an old link, the palette, an audit route or budget | V283-14, V283-17 |
| skyline / scatter / caveat line | V283-19 / V283-20 / V283-18 |
| sentence, boards / luck panel, table | V283-21 / V283-22 |
| inside an old panel | compare with `v283-before` first: there before means v278's, else V283-15 |

- [ ] **Step 1: Gate (B9), on the branch rebased on `main`**

```bash
git grep -n "PRIMARY_TOP_BUDGET\|export function primaryTopProblem\|export const THEMES" frontend/scripts/layout-audit-lib.mjs
git log main..HEAD --oneline | grep -c "v283"
git grep -n "INTERIM_NOTE\|not built yet" -- frontend/src ':!*.spec.ts'
```

Expected: all three names; at least one commit for each of V283-1 to V283-22; the last command prints nothing.

- [ ] **Step 2: The narrow tests of this release, by file**

Run `/replicate-prod-db` first. Then every test file the branch touched, one at a time:

```bash
for t in $(git diff --name-only --diff-filter=AM main...HEAD -- 'tests/**/test_*.py'); do
  python scripts/dev/testrun.py file "$t" || echo "FAILED $t"
done
for s in $(git diff --name-only --diff-filter=AM main...HEAD -- 'frontend/src/**/*.spec.ts'); do
  node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include "${s#frontend/}" || echo "FAILED $s"
done
node --test frontend/scripts/layout-audit-lib.test.mjs
frontend/node_modules/.bin/tsc -p frontend/tsconfig.spec.json --noEmit
git diff --stat main...HEAD -- 'tests/admin_perf/golden/analytics_by_dimension_*.json'
```

Expected: no `FAILED` line, no type error, and the last command prints nothing (those goldens stay as they were). No
full suite: CI runs it after the push.

- [ ] **Step 3: Layout audit**

Local instance as in V283-1 Step 6 (`npm --prefix frontend run build`, `python admin_ui.py`). One run at a time:

```bash
W=390,640,768,1023,1024,1440
for theme in desk navy; do
  node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --only /insights/analytics --widths $W \
    --theme $theme --open detail,dialog,fullscreen --measure primary-top || echo "exit $? ($theme)"
done
node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --only /insights/analytics --widths $W \
  --theme desk --session viewer --measure primary-top || echo "exit $? (viewer)"
```

Expected: three runs, each exit 0, no `STALE` line for an Analytics route, and the report names all eleven Analytics
routes in the admin runs and ten (no Tuning) in the viewer run. If `--only` takes one exact route, run it once per
route of V283-17's list.

- [ ] **Step 4: Old links, the viewer and the keyboard, in a browser**

Write `logs/v283-release1/check.mjs` (never committed) and run it from the repository root. It reads the credentials
inside the process and prints none:

```js
import { createRequire } from 'node:module';
import { join } from 'node:path';
const { chromium } = createRequire(join(process.cwd(), 'frontend/package.json'))('playwright');
process.loadEnvFile('.env');
const BASE = 'http://localhost:1234', A = '/insights/analytics';
const E = process.env;
const LOGINS = { admin: [E.ADMIN_USERNAME, E.ADMIN_PASSWORD], viewer: [E.AUDIT_VIEWER_USERNAME, E.AUDIT_VIEWER_PASSWORD] };
// [link, selected tab, pressed view or null, element in the tab body]
const LINKS = [
  [`${A}?tab=attribution`, 'Edge', 'What pays', 'sb-attribution-tab'],
  [`${A}?tab=partials`, 'Execution', 'Runner', 'sb-partials-tab'],
  [`${A}?tab=cancels`, 'Execution', 'Cancelled', 'sb-cancels-tab'],
  ['/cancels', 'Execution', 'Cancelled', 'sb-cancels-tab'],
  ['/trades/cancels', 'Execution', 'Cancelled', 'sb-cancels-tab'],
  [`${A}?tab=rth-cf`, 'Execution', '23h vs regular', 'sb-rth-cf-tab'],
  [`${A}?tab=performance`, 'Overview', null, 'sb-overview-tab'],
  [`${A}?tab=strategies`, 'Edge', 'What pays', 'sb-attribution-tab'],
  [`${A}?tab=calibration`, 'Edge', 'What pays', 'sb-attribution-tab'],
  [`${A}?tab=edge&view=still`, 'Edge', 'Still working?', 'sb-edge-tab'],
  [`${A}?tab=tickers`, 'Tickers', null, 'sb-tickers-tab'],
];
let bad = 0;
const check = (name, ok, saw = '') => { if (!ok) bad += 1; console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${ok ? '' : ` -- ${saw}`}`); };
const browser = await chromium.launch();
for (const [role, [username, password]] of Object.entries(LOGINS)) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, serviceWorkers: 'block' });
  const page = await context.newPage();
  await page.goto(BASE, { waitUntil: 'domcontentloaded' });
  const signedIn = await page.evaluate(async (body) => (await fetch('/api/v1/session', { method: 'POST', credentials: 'include',
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })).ok, { username, password });
  check(`${role} signs in`, signedIn);
  if (!signedIn) continue;
  for (const [link, tab, view, body] of LINKS) {
    await page.goto(BASE + link, { waitUntil: 'domcontentloaded' });
    await page.locator(`.tab-body ${body}`).waitFor({ timeout: 15_000 }).catch(() => {});
    const saw = await page.evaluate(() => [
      document.querySelector('sb-tab-bar [role="tab"][aria-selected="true"]')?.textContent.trim() ?? null,
      [...document.querySelectorAll('.view-switch-row .segment')].find((b) => b.matches('.active, [aria-pressed="true"], [aria-checked="true"]'))?.textContent.trim() ?? null,
      document.querySelector('.tab-body')?.children[0]?.tagName.toLowerCase() ?? null]);
    check(`${role} ${link}`, JSON.stringify(saw) === JSON.stringify([tab, view, body]), JSON.stringify(saw));
  }
  await page.goto(`${BASE}${A}?tab=tuning`, { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(3000);
  check(`${role} ?tab=tuning`, (await page.locator('sb-tuning-tab').count() === 1) === (role === 'admin'), page.url());
  await page.goto(`${BASE}${A}?tab=tickers`, { waitUntil: 'domcontentloaded' });
  const tip = async (host) => (await page.locator(`${host} .tooltip .title`).textContent({ timeout: 5000 }).catch(() => null))?.trim() ?? null;
  for (const host of ['sb-skyline', 'sb-scatter']) {
    await page.locator(`${host} .plot`).focus();
    const first = await tip(host);
    await page.keyboard.press('ArrowRight');
    const next = await tip(host);
    check(`${role} ${host}: arrow keys move the readout`, !!first && !!next && first !== next, `${first} -> ${next}`);
    await page.keyboard.press('Escape');
  }
  await context.close();
}
const phone = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, serviceWorkers: 'block' });
const page = await phone.newPage();
await page.goto(BASE, { waitUntil: 'domcontentloaded' });
await page.evaluate(async (body) => fetch('/api/v1/session', { method: 'POST', credentials: 'include',
  headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }), { username: E.ADMIN_USERNAME, password: E.ADMIN_PASSWORD });
await page.goto(`${BASE}${A}?tab=tickers`, { waitUntil: 'domcontentloaded' });
for (const host of ['sb-skyline', 'sb-scatter']) {
  const plot = page.locator(`${host} .plot`);
  await plot.scrollIntoViewIfNeeded({ timeout: 15_000 });
  for (const share of [0.45, 0.95]) {
    const box = await plot.boundingBox();
    await page.touchscreen.tap(box.x + box.width * share, box.y + box.height / 2);
    await page.waitForTimeout(300);
    const at = await page.locator(`${host} .tooltip`).boundingBox({ timeout: 3000 }).catch(() => null);
    check(`phone ${host} at ${share}: a tap leaves a readout inside the screen`, at !== null && at.x >= 0 && at.x + at.width <= 390, JSON.stringify(at));
  }
}
check('phone: no sideways scroll', await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
await browser.close();
process.exit(bad ? 1 : 0);
```

Run: `node logs/v283-release1/check.mjs`
Expected: only `ok` lines, exit 0. A `FAIL … signs in` for the viewer means the `AUDIT_VIEWER_*` account is missing on the
local instance: ask the controller, never make one up. If every view reads `null`, take the selected-state marker from
`frontend/src/app/ui/segmented.ts` and correct the script, not the page.

- [ ] **Step 5: Screenshots after, and every old panel found**

The old `?tab=` routes are shot again: each now lands on its new screen, so `v283-before` has a partner of the same name.

```bash
W=390,640,768,1023,1024,1440
for r in "insights/analytics" "insights/analytics?tab=attribution" "insights/analytics?tab=execution" \
         "insights/analytics?tab=edge" "insights/analytics?tab=pipeline" "insights/analytics?tab=tuning" \
         "insights/analytics?tab=partials" "insights/analytics?tab=cancels" "insights/analytics?tab=rth-cf" \
         "insights/analytics?tab=benchmark" "insights/analytics?tab=tickers" "insights/analytics?tab=edge&view=still"; do
  python scripts/dev/ui_screenshot_diff.py capture --label v283-release1 --record-har --widths $W --only "$r" || break
  python scripts/dev/ui_screenshot_diff.py capture --label v283-release1 --replay-har --widths $W --only "$r" || break
done
```

Expected: each run ends on `100% …`, exit 0. `compare` is not used: the page top changed on purpose.

**Look at the images**; a capture that nobody opened proves nothing. Tickers: all six widths in both themes. Every other
route: 390 and 1440 in `desk`, its `v283-before` partner beside it. For Tickers, write down for each image:

- the sentence, the caveat and the whole skyline are on screen before the boards; the lead has no box;
- no two labels touch, none is cut off; faded columns can still be seen on `navy`;
- no ticker is on both boards; "Few trades" can be read at 390;
- the luck band can be told from the ground in both themes, and the named dots from the muted ones;
- at 640 and 768 the boards are one below the other, and only the table's own box scrolls.

Then copy this list into the report and tick each row against the two images. Release 1 moves panels and changes none:

| Old tab | Must be found, unchanged, in |
|---|---|
| Overview: figures, equity, drawdown, by month, outcome, R distribution, Daily R, variance band | Overview |
| Attribution: Contribution, sample size, Strategy × horizon, By horizon, direction, weekday, month, breakdown with its measure switch | Edge, What pays |
| Edge: Rolling ExpR, Rolling win rate, cumulative R, calibration, Live loss watch, drift | Edge, Still working? (`?tab=edge&view=still`) |
| Execution: verdict, Overrides vs engine, exit reasons, hold time, exit efficiency, Journal | Execution, Exits |
| Partials: funnel, runner verdict, tiles, endings, TP2 ladder, split, giveback, holds, breakdown | Execution, Runner |
| Cancels / 23h vs RTH: everything | Execution, Cancelled / 23h vs regular |
| Benchmark, Pipeline, Tuning | the tabs of the same name |

The old `?tab=edge` link opens What pays now: that is the spec's default view, so compare the old Edge images with the
`view=still` route. Any missing row stops the task `BLOCKED:`.

- [ ] **Step 6: The rule in `ui-design.md`**

In the bullet "**Charts draw their axes and name their unit (v277 §3.3).**", after the sentence on the dot plot's labels, add:

> The skyline takes a required `unit` (v283). A chart of many small marks (skyline, scatter with `selectable`) picks the
> mark nearest to the pointer, is one tab stop moved through with the arrow keys, and drops the less important of two
> colliding labels: `ui/chart/marks.ts` (`nearestMark`, `stepMark`, `fitLabels`, `flipWidth`), never a hit circle per mark.

Then `git grep -n "Charts draw their axes\|nearest" AGENTS.md`: if the bullet is mirrored there, add the rule in one
clause. Run `python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py`. Expected: PASS.

Run: `python scripts/dev/guide_sources.py main..HEAD`
Expected: `guide: no chapter sources touched`. If it names a chapter, stop `BLOCKED:` with its name.

- [ ] **Step 7: Commit, and hand over**

```bash
git add docs/claude/ui-design.md
git status --short        # add AGENTS.md or layout-audit.allow.json only if changed above
git commit -m "docs(ui): dense charts pick the nearest mark and are one tab stop (v283)"
```

Append to `.superpowers/sdd/progress.md` in the main checkout, and put the same in the report:

```markdown
## v283 release 1 check (V283-23, <date>)
Audit: desk <exit>, navy <exit>, viewer <exit>. Links script: <n> ok. Screenshots: v283-release1, <n> images opened.
Old panels: all rows found | missing: <rows>. Guide: no chapter. Verdict: READY | BLOCKED: <finding, owner>.
```

Stop the local instance that you started. The implementer's work ends here.

- [ ] **Step 8 (controller only): production look around the release**

Merge, push, the CI watch and the deploy are done by the repository's own practice (`working-conventions.md`
§ Pipeline watch, the `/deploy` skill). Just before the deploy, and again once the new image has run for about 30
minutes in the same market session, read only:

```bash
bash scripts/ops/ssh-hetzner.sh "docker stats --no-stream --format 'table {{.Name}}\t{{.MemUsage}}\t{{.MemPerc}}'"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -c \"SELECT key, computed_at, stale_inputs, now() - computed_at AS age FROM admin_snapshots WHERE key LIKE 'analytics.%' ORDER BY key\""
```

Expected after the deploy: refresher and admin each under 80% of their compose limit (the resource watch's own warning
line) and the refresher no more than about 50 MB above the earlier look; a row for `analytics.tickers` that is fresh and
not stale, and every row seen before still there and fresh. Then open `https://bomeo-capital.com/insights/analytics?tab=tickers`
and one old link (`?tab=partials`) with Playwright. A miss is a finding for V283-5, before wave 11 starts. Write both
looks into `progress.md`. Nothing on production is changed by this step.
