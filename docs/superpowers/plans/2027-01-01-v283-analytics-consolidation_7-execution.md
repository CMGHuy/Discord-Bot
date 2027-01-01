# v283 — Analytics consolidation — part 7: columns, vertical waterfall, mirrored histogram, flow, Exits, Runner

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2027-01-01-v283-analytics-consolidation-design.md](../specs/2027-01-01-v283-analytics-consolidation-design.md) (§ 5, § 6, § 8)

Global constraints, shared contracts (S6, S7, S10 to S12, C1, C2, C7 to C10), the **v278 assumptions** table,
parallelisation and the task ledger live in the index:
[2027-01-01-v283-analytics-consolidation_0-index.md](2027-01-01-v283-analytics-consolidation_0-index.md).
Release 2, after part 6. V283-30 to V283-33 share `gallery.ts`: run them in id order, then V283-34, V283-34b, V283-35.

Mockup: `docs/superpowers/specs/v283-mockups/1-analytics-tabs.html`. Later definitions in that file replace earlier
ones; the spec text wins over both. Its labels "Not recorded" and "did not reach it" for open trades are wrong and not copied.

Commands used below, from the repository root (never `cd frontend`):

- Angular spec: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/<path>.spec.ts`
- Spec type check: `frontend/node_modules/.bin/tsc -p frontend/tsconfig.spec.json --noEmit`

Spec helpers used by all four chart tasks, copied into each spec file: `clean(element)` from `ui/result-grid.spec.ts`
(text nodes joined by one space); `point(type, x, pointerType?)`, `press(key)` and `focus(type)` from
`ui/skyline.spec.ts`, sent to `.plot`. jsdom has no layout, so a test that needs a narrow chart replaces the
component's width signal **before the first `detectChanges()`**:
`(fixture.componentInstance as unknown as { w: Signal<number> }).w = signal(326);`

"The pointer rules of V283-19" means its Step 3: one `div.plot` as the only tab stop, `picked` as a `linkedSignal`
that drops on new data, `nearestMark`, `stepMark`, `flipWidth`, a tap that survives the finger lifting, Escape and blur.

# Phase 7 — Execution

### Task V283-30: `sb-histogram`: columns

**Model:** sonnet — an opt-in second drawing inside a component six panels already use; the default must not move.

**Files:**
- Modify: `frontend/src/app/ui/histogram.ts`, `histogram.component.scss`, `histogram.spec.ts`
- Modify: `frontend/src/app/ui/hit-area.spec.ts` (`PADDED` gains one row)
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts` (demo after the first `<sb-histogram`)

**Interfaces:**
- Consumes: `nearestMark`, `stepMark`, `fitLabels`, `flipWidth` (V283-18); `chartWidth(host, fallback)`; `lineChartTicks(min, max, count)`, `tickLabels(ticks)`, `axisGutter(labels)` from `ui/chart/svg-axis.ts`; `DrawIn`; `num` from `ui/format.ts`.
- Produces (C7, used by V283-34 and V283-43):

```ts
export type HistogramTone = 'auto' | 'pos' | 'neg' | 'ink';
/** `columns` draws the bins upright in SVG, as one tab stop; `bars` is the list of rows every caller had. */
readonly orientation = input<'bars' | 'columns'>('bars');
/** `auto` keeps the sign rule of `isNegative`; the other three colour every bin alike. */
readonly tone = input<HistogramTone>('auto');
```

  `bins`, `unit`, `max`, `markers`, `showCounts` and `isNegative` work in both. `referenceLine` is drawn by `bars` only:
  no caller combines the two; its comment says so.

Look: mockup `1-analytics-tabs.html`, `slim(rows, w, h, o)` at lines 165 and 166.

- [ ] **Step 1: Write the failing tests** (append to `histogram.spec.ts`; the existing tests stay unedited: they are the pin for the default)

```ts
const FOUR: HistogramBin[] = [
  { label: '−1R', count: 8 }, { label: '0R', count: 20 }, { label: '1R', count: 0 }, { label: '2R', count: 4 }];

function columns(over: Record<string, unknown> = {}, width?: number) {
  TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  const fixture = TestBed.createComponent(Histogram);
  if (width) (fixture.componentInstance as unknown as { w: Signal<number> }).w = signal(width);
  for (const [k, v] of Object.entries({ bins: FOUR, unit: 'trades', orientation: 'columns', ...over })) fixture.componentRef.setInput(k, v);
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  const num = (e: Element, name: string) => Number(e.getAttribute(name));
  const cols = () => [...el.querySelectorAll('rect.col')];
  const texts = (selector: string) => [...el.querySelectorAll(selector)].map(clean);
  return { fixture, el, num, cols, texts };      // plus plot, tip, point, press, focus
}

describe('Histogram columns (v283 §5)', () => {
  beforeEach(() => TestBed.resetTestingModule());

  it('is off by default: the list of bars, no plot', () => {
    const { el } = columns({ orientation: 'bars' });
    expect(el.querySelectorAll('li.sb-hit')).toHaveLength(4);
    expect(el.querySelector('.plot, svg, table')).toBeNull();
  });

  it('draws each used bin as a column from zero, and nothing for an empty bin', () => {
    const { cols, num, el } = columns();
    expect(cols()).toHaveLength(3);
    const base = cols().map((c) => num(c, 'y') + num(c, 'height'));
    expect(base[1]).toBeCloseTo(base[0]);
    expect(num(cols()[1], 'height') / num(cols()[0], 'height')).toBeCloseTo(20 / 8);
    expect(el.querySelector('ul')).toBeNull();
  });

  it('has a unit, round ticks, a name under every bin and a count over every used one', () => {
    const { texts } = columns();
    expect(texts('text.unit')).toEqual(['trades']);
    expect(texts('text.tick')).toEqual(['0', '5', '10', '15', '20']);
    expect(texts('text.name')).toEqual(['−1R', '0R', '1R', '2R']);
    expect(texts('text.count')).toEqual(['8', '20', '4']);
    TestBed.resetTestingModule();
    expect(columns({ showCounts: true }).texts('text.count')).toEqual(['n=8', 'n=20', 'n=4']);
  });

  it.each([
    ['auto', ['neg', 'pos', 'pos']], ['pos', ['pos', 'pos', 'pos']], ['neg', ['neg', 'neg', 'neg']], ['ink', ['ink', 'ink', 'ink']],
  ] as const)('tone %s', (tone, want) => {
    expect(columns({ tone }).cols().map((c) => c.getAttribute('data-tone'))).toEqual(want);
  });

  it('takes a tone as bars too', () => {
    const fills = (tone: string) => [...columns({ orientation: 'bars', tone }).el.querySelectorAll('.fill')].map((f) => f.className);
    expect(fills('ink').every((c) => c.includes('ink') && !c.includes('negative'))).toBe(true);
    TestBed.resetTestingModule();
    expect(fills('pos').some((c) => c.includes('negative'))).toBe(false);
  });

  it('thins the names evenly on a phone and keeps them inside the chart', () => {
    const ten = Array.from({ length: 10 }, (_, i) => ({ label: `${i * 10}–${i * 10 + 10}%`, count: i + 1 }));
    const { texts, el, num } = columns({ bins: ten }, 326);
    const names = texts('text.name');
    const stride = ten.findIndex((b) => b.label === names[1]);
    expect(stride).toBeGreaterThan(1);
    expect(names).toEqual(ten.map((b) => b.label).filter((_, i) => i % stride === 0));
    for (const t of el.querySelectorAll('text.name')) {
      const half = (axisGutter([clean(t)]) - 8) / 2;
      expect(num(t, 'x') - half).toBeGreaterThanOrEqual(0);
      expect(num(t, 'x') + half).toBeLessThanOrEqual(326);
    }
    expect(el.querySelectorAll('table.sr-only tbody tr')).toHaveLength(10);
  });

  it('stands a marker upright at its place in bin units, each label on its own row', () => {
    const { el, cols, num } = columns({ markers: [
      { position: 1.5, label: 'mean +0.21R', muted: false }, { position: 9, label: 'median', muted: true }] });
    const lines = [...el.querySelectorAll('line.marker-line')];
    expect(num(lines[0], 'x1')).toBeCloseTo(num(cols()[1], 'x') + num(cols()[1], 'width') / 2);
    expect(num(lines[1], 'x1')).toBeLessThanOrEqual(640);                 // past the last bin: held at its end
    const labels = [...el.querySelectorAll('text.marker-name')];
    expect(labels.map(clean)).toEqual(['mean +0.21R', 'median']);
    expect(num(labels[0], 'y')).not.toBe(num(labels[1], 'y'));
    expect(lines[1].classList.contains('muted')).toBe(true);
  });

  it('reads the nearest bin by pointer and by keyboard, an empty one too', () => {
    const { el, cols, num, point, press, focus, tip } = columns();
    point('pointermove', num(cols()[0], 'x') + 2);
    expect(tip()).toBe('−1R 8 trades');
    point('pointerleave', 0);
    expect(tip()).toBe('');
    expect(el.querySelectorAll('[tabindex="0"]')).toHaveLength(1);
    focus('focus');
    press('ArrowRight');
    press('ArrowRight');
    expect(tip()).toBe('1R 0 trades');
    expect(press('Tab')).toBe(false);
  });

  it('copes with one bin, all zeros and none', () => {
    expect(columns({ bins: [{ label: 'a', count: 3 }] }).cols()).toHaveLength(1);
    TestBed.resetTestingModule();
    expect(columns({ bins: [{ label: 'a', count: 0 }] }).el.innerHTML).not.toContain('NaN');
    TestBed.resetTestingModule();
    expect(columns({ bins: [] }).el.querySelector('svg, table')).toBeNull();
  });
});
```

In `hit-area.spec.ts`, directly after the existing `histogram.ts` row of `PADDED`:

```ts
    // v283: ten upright bins are under 44px each on a phone, so the whole plot is the target and the nearest bin answers.
    ['src/app/ui/histogram.ts', /<div class="plot"[^>]*tabindex="0"/],
```

- [ ] **Step 2: Run them to see them fail**

Run the Angular spec command for `ui/histogram` and `ui/hit-area`.
Expected: FAIL, `Can't set value of the 'orientation' input` and the missing markup.

- [ ] **Step 3: Implement**

Put today's template in `@if (orientation() === 'bars') { … } @else if (bins().length) { <div class="plot">… }`, unchanged
but for two class bindings on `.fill`: `[class.negative]` reads `toneOf(bin) === 'neg'` and `[class.ink]` reads
`toneOf(bin) === 'ink'`. `toneOf(bin)` is `tone()` unless it is `auto`, then `isNegative()(bin) ? 'neg' : 'pos'`. With
`auto` no class changes.

Columns, 1 unit = 1px, `protected readonly w = chartWidth(…, 640)`:

| Piece | Rule |
|---|---|
| height | 220, plus 16 for each marker; 22 on top for the unit, then the marker rows, then 18 for the counts; 26 below for the names |
| count axis | 0 to `max()` or the largest count, 1 when that is 0; `lineChartTicks(0, top, 4)`, only whole numbers kept; gutter `axisGutter(labels)`; tick lines `--border`, zero `--border-strong` |
| columns | equal steps over `w − gutter − 4`; width `max(2, min(24, step − 4))`, centred; `data-tone` `pos` / `neg` / `ink` to `--pos` / `--neg` / `--text-secondary`; none for a count of 0 |
| names | every `ceil(axisGutter([longest label]) / step)`-th label, centred under its column and moved inwards where it would leave the chart |
| counts | 6 above the column through `fitLabels`, the larger count wins; `n=` in front with `showCounts` |
| markers | dashed line over the plot at `gutter + step * clamp(position, 0, bins)`; label in its own row on top, anchor `start` in the left half, `end` in the right half |

Interaction by the pointer rules of V283-19 over the column centres. Tooltip: title `bin.label`, one row
`{ value: num(count, 0), label: unit() }`. The plot's `aria-label` is `unit() + '. Arrow keys move between ' + bins().length + ' columns.'`;
the `.sr-only` table has the heads `Group` and the unit, each row's name in a `th scope="row"`. `[sbDrawIn]="'histogram:' + unit()"` sits on the SVG.
Each drawn text is at `--text-micro`.

Gallery: `<sb-histogram [bins]="histogramBins" unit="trades" orientation="columns" />`.

- [ ] **Step 4: Run to see it pass**

Run the Angular spec command for `ui/histogram`, `ui/hit-area`, `ui/svg-colour`, `ui/type-gates`, `ui/motion-home`,
`workspaces/gallery/gallery` and, as callers of the default, `workspaces/analytics/tabs/pipeline` and
`workspaces/analytics/tabs/overview`. Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/histogram.ts frontend/src/app/ui/histogram.component.scss frontend/src/app/ui/histogram.spec.ts frontend/src/app/ui/hit-area.spec.ts frontend/src/app/workspaces/gallery/gallery.ts
git commit -m "feat(ui): histogram can draw upright columns (v283)"
```

### Task V283-31: `sb-waterfall`: vertical from 1024

**Model:** sonnet — a second layout whose bars must join and end at the net; the old layout stays byte for byte.

**Files:**
- Modify: `frontend/src/app/ui/waterfall.ts`, `waterfall.component.scss`, `waterfall.spec.ts`
- Modify: `frontend/src/app/ui/hit-area.spec.ts` (`PADDED` gains one row; the existing waterfall row stays true)
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts` (demo after the waterfall's)

**Interfaces:**
- Consumes: `fitLabels`, `flipWidth` (V283-18); `lineChartTicks`, `tickLabels`, `axisGutter`; `ViewportService.isNarrow`, `viewportStub`; `DrawIn`.
- Produces (C8, used by V283-34):

```ts
/** `auto`: upright columns from 1024, rows below with room for a full label, the net bar in ink. */
readonly layout = input<'rows' | 'auto'>('rows');
/** At most two lines of `max` characters, broken at a space; what does not fit ends in "…". */
export function wrapLabel(label: string, max: number): string[];
```

  `steps`, `unit`, `format` and `totalLabel` work in both. The net is the sum of the steps, as today; no total comes in.

Look: mockup `1-analytics-tabs.html`, `waterfall(w)` at lines 211 to 214 and `hfall()` at 215 and 216. Its sloped phone labels and fixed scale are not copied.

- [ ] **Step 1: Write the failing tests** (append to `waterfall.spec.ts`; the existing tests stay unedited)

```ts
const STEPS: WaterfallStep[] = [
  { label: 'Second target', value: 30, n: 10 }, { label: 'Ran out of time', value: 5, n: 5 },
  { label: 'Stop loss', value: -20, n: 20 }, { label: 'Reason unclear', value: -0.3, n: 3 }];

function auto(steps: WaterfallStep[], viewport: Viewport, over: Record<string, unknown> = {}, width?: number) {
  at(viewport, viewport !== 'xs');                                       // the helper above
  const fixture = TestBed.createComponent(Waterfall);
  if (width) (fixture.componentInstance as unknown as { width: Signal<number> }).width = signal(width);
  for (const [k, v] of Object.entries({
    steps, unit: 'Total R', layout: 'auto', totalLabel: 'Net result', format: (v: number) => `${signed(v, 1)}R`, ...over,
  })) fixture.componentRef.setInput(k, v);
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  const bars = [...el.querySelectorAll('rect.bar')].map((b) => {
    const [x, y, w, h] = ['x', 'y', 'width', 'height'].map((name) => Number(b.getAttribute(name)));
    return { x, y, w, h, tone: b.getAttribute('data-tone') };
  });
  /** Without the <title>, which repeats the whole name. */
  const shown = (e: Element) => {
    const copy = e.cloneNode(true) as Element;
    copy.querySelectorAll('title').forEach((t) => t.remove());
    return clean(copy);
  };
  return { fixture, el, bars, texts: (s: string) => [...el.querySelectorAll(s)].map(shown) };
}

describe('wrapLabel (v283 §5)', () => {
  it.each([
    ['Second target', 20, ['Second target']], ['Ran out of time', 10, ['Ran out of', 'time']],
    ['Closed near zero', 10, ['Closed', 'near zero']],
    ['Support bounce with volume confirmation', 10, ['Support', 'bounce wi…']], ['', 10, ['']],
  ] as const)('%s in %i', (label, max, want) => expect(wrapLabel(label, max)).toEqual(want));
});

describe('Waterfall auto layout (v283 §5)', () => {
  beforeEach(() => TestBed.resetTestingModule());

  it.each([['xs', false], ['sm', false], ['md', true], ['lg', true], ['xl', true]] as const)('%s: upright %s', (viewport, upright) => {
    expect(auto(STEPS, viewport).el.querySelectorAll('rect.hit.column').length > 0).toBe(upright);
  });

  it('keeps the rows at every width without the input', () => {
    const { el } = auto(STEPS, 'xl', { layout: 'rows' });
    expect(el.querySelector('rect.hit.column, line.join, table')).toBeNull();
  });

  it('starts each column where the last one ended and stands the net on zero', () => {
    const { bars, el } = auto(STEPS, 'md');
    const [target, time, stop, unclear, net] = bars;
    expect(time.y + time.h).toBeCloseTo(target.y);                        // 30, then 30 to 35
    expect(stop.y).toBeCloseTo(time.y);                                   // 35 down to 15
    expect(unclear.y).toBeCloseTo(stop.y + stop.h);
    expect(net.y + net.h).toBeCloseTo(target.y + target.h);               // both on zero
    expect(net.h / target.h).toBeCloseTo(14.7 / 30);
    expect(bars.map((b) => b.tone)).toEqual(['pos', 'pos', 'neg', 'neg', 'total']);
    expect(el.querySelectorAll('line.join')).toHaveLength(4);
  });

  it('names every step in full and prints its value, the unit and round ticks', () => {
    const { texts } = auto(STEPS, 'lg', {}, 1200);
    expect(texts('text.label')).toEqual(['Second target', 'Ran out of time', 'Stop loss', 'Reason unclear', 'Net result']);
    expect(texts('text.value')).toEqual(['+30.0R', '+5.0R', '−20.0R', '−0.3R', '+14.7R']);
    expect(texts('text.unit')).toEqual(['Total R']);
    expect(texts('text.tick')).toEqual(['0', '10', '20', '30']);
  });

  it('follows a book that ends below zero', () => {
    const { bars } = auto([{ label: 'Stop loss', value: -5 }, { label: 'Second target', value: 2 }], 'md');
    expect(bars[0].y).toBeCloseTo(bars[2].y);                             // the loss and the net both hang from zero
    expect(bars[2].h / bars[0].h).toBeCloseTo(3 / 5);
  });

  it('copes with one step, all zeros, and a label without a space', () => {
    expect(auto([{ label: 'Stop loss', value: -1 }], 'md').bars).toHaveLength(2);
    TestBed.resetTestingModule();
    const { el, bars, texts } = auto([{ label: 'Abcdefghijklmnopqrstuvwxyzabcdefghijk', value: 0 }], 'md', {}, 240);
    expect(el.innerHTML).not.toContain('NaN');
    expect(bars.every((b) => b.h >= 2)).toBe(true);
    expect(texts('text.label')[0]).toContain('…');
  });

  it('in rows on a phone keeps full names and every value right of its bar, inside the chart', () => {
    const { el, texts } = auto(STEPS, 'xs', {}, 326);
    expect(texts('text.label')).toEqual(['Second target', 'Ran out of time', 'Stop loss', 'Reason unclear', 'Net result']);
    const values = [...el.querySelectorAll('text.value')];
    expect(values.map((t) => t.getAttribute('text-anchor'))).toEqual(Array(5).fill('start'));
    for (const t of values) expect(Number(t.getAttribute('x')) + axisGutter([clean(t)]) - 8).toBeLessThanOrEqual(326);
    expect([...el.querySelectorAll('rect.hit')].every((r) => Number(r.getAttribute('height')) >= 44)).toBe(true);
  });

  it.each(['xs', 'lg'] as const)('gives the value, the unit and the trades at %s, and a table for screen readers', (viewport) => {
    const { fixture, el, texts } = auto(STEPS, viewport);
    el.querySelectorAll('rect.hit')[2].dispatchEvent(new FocusEvent('focus'));
    fixture.detectChanges();
    expect(clean(el.querySelector('.tooltip'))).toBe('Stop loss −20.0R Total R 20 trades');
    expect(texts('table.sr-only tbody tr')).toEqual([
      'Second target +30.0R 10', 'Ran out of time +5.0R 5', 'Stop loss −20.0R 20', 'Reason unclear −0.3R 3', 'Net result +14.7R']);
  });

  it('fills the net with ink, never the interactive accent', () => {
    expect(ruleBody(componentCss('app/ui/waterfall.ts'), ":host(.auto) .bar[data-tone='total']")).toContain('fill: var(--text-secondary);');
  });
});
```

In `hit-area.spec.ts`, after the waterfall row of `PADDED`:

```ts
    // v283: an upright step is wider than 44px from 1024 (at most a dozen steps), and its hit area is its full height.
    ['src/app/ui/waterfall.ts', /<rect class="hit column"[^>]*\[attr\.width\]="step\(\)"[^>]*tabindex="0"/],
```

- [ ] **Step 2: Run them to see them fail**

Run the Angular spec command for `ui/waterfall` and `ui/hit-area`.
Expected: a build error, `no exported member 'wrapLabel'`.

- [ ] **Step 3: Implement**

`host: { '[class.auto]': "layout() === 'auto'" }`; `upright = computed(() => layout() === 'auto' && !viewport.isNarrow())`. The
template gets `@if (upright()) { <svg>…columns… } @else { …today's svg… }` inside `.host`. The existing `width`, `runs` and
`domain` feed both. Keep the `HIT = 48`, `class="hit"` and `rowH` text the hit-area gate matches.

Upright, 1 unit = 1px:

| Piece | Rule |
|---|---|
| height | 340; 30 free on top (unit text, then a value over the tallest column), 44 below for two label lines |
| value axis | `domain()`, 0 to 1 when both ends are 0; `lineChartTicks(min, max, 5)` by `tickLabels`; gutter `axisGutter(labels)`; tick lines `--border`, zero `--border-strong` |
| columns | `step() = (width − gutter) / (steps + 1)`; width `min(56, step − 10)`, at least 4; from `y(run start)` to `y(run end)`, at least 2 high |
| joins | `line.join` at `y(run end)` from a column's right edge to the next one's left edge, `--border-strong` |
| labels | `wrapLabel(label, floor((step − 4) / charPx))`, each line a `tspan`, the whole name as `<title>`; `charPx = (axisGutter(['0000000000']) − axisGutter([''])) / 10` |
| values | 6 above the column's upper end, through `fitLabels` with `y` and a height of 14; priority `abs(value)`, the net highest |
| hit | `<rect class="hit column" [attr.width]="step()" … tabindex="0">`, full height, same four handlers as a row |

Rows under `auto`: the label column is `min(0.4 * width, max(LABEL_W, axisGutter(labels)))`, a label is shortened only where it
exceeds it; values are anchored `start` at the bar's right end, so only the right side reserves room,
`axisGutter([longest value])`, and none is reserved left; each row but the last has its `line.join` down to the next. With `layout` `rows`
every number stays as today.

`show()` labels the value row `unit()` under `auto`, else `contribution` as today. The `.sr-only` table (heads `Step`, the unit,
`Trades`) is drawn under `auto` only. The SVG's `aria-label` is `unit() + ' step by step, ending at ' + totalLabel()` under `auto`.
`[sbDrawIn]="'waterfall:' + unit()"` goes on the upright SVG only. SCSS: `:host(.auto) .bar[data-tone='total'] { fill: var(--text-secondary); }`;
neutral ink, since amber stays interactive.

Gallery: a panel `Waterfall -- upright from 1024, rows below` with `[steps]="waterfallSteps" unit="ExpR (R)" layout="auto"`.

- [ ] **Step 4: Run to see it pass**

Run the Angular spec command for `ui/waterfall`, `ui/hit-area`, `ui/svg-colour`, `ui/type-gates`, `ui/motion-home`,
`workspaces/gallery/gallery` and `workspaces/analytics/tabs/partials` (a caller of the default until V283-35). Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/waterfall.ts frontend/src/app/ui/waterfall.component.scss frontend/src/app/ui/waterfall.spec.ts frontend/src/app/ui/hit-area.spec.ts frontend/src/app/workspaces/gallery/gallery.ts
git commit -m "feat(ui): waterfall stands upright from 1024 (v283)"
```

### Task V283-32: `sb-mirrored-histogram`

**Model:** sonnet — one new SVG component on the shared chart kit; the one-sided case is pinned by the tests.

**Files:**
- Create: `frontend/src/app/ui/mirrored-histogram.ts`, `mirrored-histogram.component.scss`, `mirrored-histogram.spec.ts`
- Modify: `frontend/src/app/ui/svg-colour.spec.ts` (`SVG_PRIMITIVES` gains `'mirrored-histogram'`)
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts` (demo after V283-31's)

**Interfaces:**
- Consumes: `nearestMark`, `stepMark`, `flipWidth` (V283-18); `chartWidth`, `lineChartTicks`, `axisGutter`; `ChartTooltip`, `HoverState`; `DrawIn`; `fixed` from `ui/format.ts`.
- Produces (C9, used by V283-34):

```ts
export interface MirroredBin {
  /** The axis text at the bin's LEFT edge, short and unique ("4 min"). */
  label: string;
  /** Percent of that side, 0 to 100; both halves share one scale. */
  up: number; down: number;
  /** The bin in full for the tooltip's title and the table ("4 min to 8 min: 30 winners, 20 losers"). */
  detail: string;
}
/** `at` in bin units: 0 is the left edge of the first bin, 1.5 the middle of the second. */
export interface MirroredMedian { at: number; label: string }
// <sb-mirrored-histogram [bins] upLabel downLabel [upMedian] [downMedian] unit label>   class MirroredHistogram
readonly bins = input.required<readonly MirroredBin[]>();
readonly upLabel = input.required<string>();      // "Winners"
readonly downLabel = input.required<string>();    // "Losers"
readonly upMedian = input<MirroredMedian | null>(null);
readonly downMedian = input<MirroredMedian | null>(null);
readonly unit = input.required<string>();         // "% of each side"
readonly label = input.required<string>();        // the chart's accessible name
```

  The values are shares, so the component writes them as `fixed(v, 1) + '%'`; it has no `format`.

Look: mockup `1-analytics-tabs.html`, `butterfly(w)` at lines 217 and 218.

- [ ] **Step 1: Write the failing tests (`mirrored-histogram.spec.ts`)**

```ts
const bin = (label: string, up: number, down: number): MirroredBin => ({ label, up, down, detail: `From ${label}` });
const FOUR = [bin('4 min', 6.5, 3.6), bin('8 min', 20, 10), bin('16 min', 0, 25), bin('32 min', 13.5, 0)];
// render(over = {}, width?) mounts it with FOUR, upLabel "Winners", downLabel "Losers", unit "% of each side",
// label "Time held" and returns { el, num, texts, plot, tip, point, press, focus }; num(element, attribute)

describe('MirroredHistogram (v283 §5)', () => {
  beforeEach(() => TestBed.resetTestingModule());

  it('grows both sides from one line on one scale, and draws nothing for an empty share', () => {
    const { el, num } = render();
    const up = [...el.querySelectorAll('rect.up')], down = [...el.querySelectorAll('rect.down')];
    expect([up.length, down.length]).toEqual([3, 3]);
    const zero = num(el.querySelector('line.zero')!, 'y1');
    for (const r of up) expect(num(r, 'y') + num(r, 'height')).toBeCloseTo(zero);
    for (const r of down) expect(num(r, 'y')).toBeCloseTo(zero);
    expect(num(up[1], 'height') / num(down[1], 'height')).toBeCloseTo(2);      // 20% up, 10% down
  });

  it('ticks both halves alike, without a minus: a share below the line is not negative', () => {
    const { texts } = render();
    expect(texts('text.tick')).toEqual(['20%', '10%', '0%', '10%', '20%']);
    expect(texts('text.unit')).toEqual(['% of each side']);
    expect(texts('text.side')).toEqual(['Winners', 'Losers']);
    expect(texts('text.name')).toEqual(['4 min', '8 min', '16 min', '32 min']);
  });

  it('marks each median at its place, on its own side', () => {
    const { el, num, texts } = render({ upMedian: { at: 1.5, label: 'Median 12 min' }, downMedian: { at: 2.5, label: 'Median 24 min' } });
    const line = (side: string) => el.querySelector(`line.median[data-side="${side}"]`)!;
    const second = el.querySelectorAll('rect.up')[1], third = el.querySelectorAll('rect.down')[2];
    const zero = num(el.querySelector('line.zero')!, 'y1');
    expect(num(line('up'), 'x1')).toBeCloseTo(num(second, 'x') + num(second, 'width') / 2);
    expect(num(line('down'), 'x1')).toBeCloseTo(num(third, 'x') + num(third, 'width') / 2);
    expect(Math.max(num(line('up'), 'y1'), num(line('up'), 'y2'))).toBeCloseTo(zero);
    expect(Math.min(num(line('down'), 'y1'), num(line('down'), 'y2'))).toBeCloseTo(zero);
    expect(texts('text.median-name')).toEqual(['Median 12 min', 'Median 24 min']);
  });

  it.each([0, 3.9, 4, 99])('keeps a median label at %d clear of the side name and inside a phone chart', (at) => {
    const { el, num } = render({ upMedian: { at, label: 'Median 12 min' } }, 326);
    const name = el.querySelector('text.median-name')!, side = el.querySelector('text.side')!;
    expect(num(name, 'x')).toBeGreaterThanOrEqual(num(side, 'x') + axisGutter(['Winners']) - 8);
    expect(num(name, 'x') + axisGutter(['Median 12 min']) - 8).toBeLessThanOrEqual(326);
    expect(num(el.querySelector('line.median')!, 'x1')).toBeLessThanOrEqual(326);
  });

  it('says in the empty half that a side is missing, and draws no median for it', () => {
    const { texts, el } = render({ bins: [bin('4 min', 100, 0)], downMedian: null });
    expect(texts('text.none')).toEqual(['No losers in this result.']);
    expect(el.querySelectorAll('rect.up')).toHaveLength(1);
    TestBed.resetTestingModule();
    expect(render({ bins: [bin('4 min', 0, 100)] }).texts('text.none')).toEqual(['No winners in this result.']);
  });

  it('thins the time labels evenly when nineteen bins meet a phone', () => {
    const many = Array.from({ length: 19 }, (_, i) => bin(`${i} days`, 1 + i, 19 - i));
    const { el, texts } = render({ bins: many }, 326);
    const names = texts('text.name');
    const stride = many.findIndex((b) => b.label === names[1]);
    expect(stride).toBeGreaterThan(1);
    expect(names).toEqual(many.map((b) => b.label).filter((_, i) => i % stride === 0));
    expect([...el.querySelectorAll('rect.up')].every((r) => Number(r.getAttribute('width')) >= 2)).toBe(true);
  });

  it('reads the nearest bin with both sides, also where one has no bar', () => {
    const { el, num, point, tip } = render();
    const second = el.querySelectorAll('rect.up')[1];
    point('pointermove', num(second, 'x') + 1);
    expect(tip()).toBe('From 8 min 20.0% Winners 10.0% Losers');
    point('pointermove', 9999);
    expect(tip()).toBe('From 32 min 13.5% Winners 0.0% Losers');
  });

  it('is one tab stop, walked with the arrow keys', () => {
    const { el, focus, press, tip } = render();
    expect(el.querySelectorAll('[tabindex="0"]')).toHaveLength(1);
    focus('focus');
    press('ArrowRight');
    expect(tip()).toContain('From 8 min');
    press('End');
    expect(tip()).toContain('From 32 min');
    press('Escape');
    expect(tip()).toBe('');
  });

  it('gives screen readers every bin and both medians', () => {
    const { texts } = render({ upMedian: { at: 1.5, label: 'Median 12 min' } });
    expect(texts('table.sr-only thead th')).toEqual(['Group', 'Winners', 'Losers']);
    expect(texts('table.sr-only tbody tr')[0]).toBe('From 4 min 6.5% 3.6%');
    expect(texts('table.sr-only caption')).toEqual(['Time held. Winners: Median 12 min.']);
  });

  it('draws nothing without bins', () => expect(render({ bins: [] }).el.querySelector('svg, table')).toBeNull());
});
```

- [ ] **Step 2: Run it to see it fail**

Run the Angular spec command for `ui/mirrored-histogram`. Expected: a build error, no `./mirrored-histogram`.

- [ ] **Step 3: Implement**

Geometry, 1 unit = 1px, `w = chartWidth(…, 640)`:

| Piece | Rule |
|---|---|
| height | 290: unit text in the first 18; a 20 row for the upper side name and median label; two halves of 95; a 20 row for the lower ones; 22 for the bin labels |
| value axis | one scale for both halves, 0 to the largest share of either side; `lineChartTicks(0, top, 3)` mirrored, zero once, in DOM order from top to bottom, printed as `num%`; gutter `axisGutter(labels)`; zero line `--border-strong`, the others `--border` |
| bars | equal steps over `w − gutter`; width `max(2, step − min(4, step / 4))`, centred; `--pos` up, `--neg` down; none for a share of 0 |
| side names | `text.side` at the gutter's edge in their rows, in `--text`, so the two sides never differ by colour alone |
| medians | dashed `line.median` in `--text` from the zero line to the end of its half, x from `clamp(at, 0, bins)`; label in the side's row, anchor `start`, x clamped between the end of the side name plus 6 and `w` minus the label's width |
| bin labels | centred on each bin's left edge, every `ceil(axisGutter([longest]) / step)`-th, moved inwards at both ends |

A half whose every share is 0 holds `text.none`, centred: `'No ' + label.toLowerCase() + ' in this result.'`. Interaction by the
pointer rules of V283-19 over the bin centres; tooltip title `detail`, rows `{ value: '20.0%', label: upLabel() }` and the same for the
lower side, `y` at the zero line. `[sbDrawIn]="'mirrored:' + label()"`.

Gallery: a panel `Mirrored histogram -- two sides as shares` with the `FOUR` of Step 1 and both medians.

- [ ] **Step 4: Run to see it pass**

Run the Angular spec command for `ui/mirrored-histogram`, `ui/svg-colour`, `ui/type-gates`, `ui/motion-home` and
`workspaces/gallery/gallery`. Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/mirrored-histogram.ts frontend/src/app/ui/mirrored-histogram.component.scss frontend/src/app/ui/mirrored-histogram.spec.ts frontend/src/app/ui/svg-colour.spec.ts frontend/src/app/workspaces/gallery/gallery.ts
git commit -m "feat(ui): mirrored histogram, two sides from one line (v283)"
```

### Task V283-33: `sb-flow`

**Model:** sonnet — one new SVG component whose layout is a pure function; the no-collision rule is pinned for both directions.

**Files:**
- Create: `frontend/src/app/ui/flow.ts`, `flow.component.scss`, `flow.spec.ts`
- Modify: `frontend/src/app/ui/svg-colour.spec.ts` (`SVG_PRIMITIVES` gains `'flow'`)
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts` (demo after V283-32's)

**Interfaces:**
- Consumes: `nearestMark`, `stepMark`, `flipWidth` (V283-18); `chartWidth`, `axisGutter`; `ViewportService.isPhone`; `ChartTooltip`, `HoverState`; `DrawIn`; `num`, `signed`, `ABSENT` from `ui/format.ts`.
- Produces (C10, used by V283-35):

```ts
export interface FlowEnding { id: string; label: string; n: number; value: number | null }
/** At most one branch has endings: it is the one the flow follows further. */
export interface FlowBranch { id: string; label: string; n: number; tone: 'ink' | 'muted'; endings: readonly FlowEnding[] }
export interface FlowNode {
  id: string;                                    // 'source', the branch id, or '<branch id>:<ending id>'
  kind: 'source' | 'branch' | 'ending';
  label: string; n: number; value: number | null;
  tone: 'ink' | 'muted' | 'pos' | 'neg';
  x: number; y: number; w: number; h: number;    // the bar
  /** The room this node owns, bar and text; no two slots of one column overlap. */
  slot: { top: number; bottom: number };
  text: { x: number; y: number; room: number };  // first baseline; `room` = the width the text may take
}
export interface FlowLayout { height: number; nodes: FlowNode[]; ribbons: { id: string; tone: FlowNode['tone']; d: string }[] }
export function flowLayout(source: { label: string; n: number }, branches: readonly FlowBranch[], width: number, topDown: boolean): FlowLayout;

// <sb-flow [source] [branches] valueUnit label [format]>   class Flow
readonly source = input.required<{ label: string; n: number }>();
readonly branches = input.required<readonly FlowBranch[]>();
readonly valueUnit = input.required<string>();   // drawn on the chart: "R against closing everything"
readonly label = input.required<string>();       // the chart's accessible name
readonly format = input<(v: number) => string>((v) => signed(v, 2));
```

Look: mockup `1-analytics-tabs.html`, `flow(w)` at lines 219 to 223, for the left-to-right form. Two things differ: every bar and
ribbon has **one** scale (the mockup enlarges the endings), and a phone reads from top to bottom, which the mockup does not draw.

- [ ] **Step 1: Write the failing tests (`flow.spec.ts`)**

```ts
const SOURCE = { label: 'Filled', n: 1310 };
const end = (id: string, label: string, n: number, value: number | null): FlowEnding => ({ id, label, n, value });
const REACHED: FlowBranch = {
  id: 'reached', label: 'Reached first target', n: 415, tone: 'ink', endings: [
    end('tp2', 'Second target', 170, 0.51), end('trail', 'Trailing stop', 120, 0.2), end('floor', 'Protected stop', 80, -0.33),
    end('tp1_full', 'All closed at first target', 1, 0), end('open', 'Still open', 26, null)] };       // 397: 18 have no ending
const BRANCHES: FlowBranch[] = [REACHED,
  { id: 'not_reached', label: 'Did not reach it', n: 855, tone: 'muted', endings: [] },
  { id: 'open_before', label: 'Open, not there yet', n: 40, tone: 'muted', endings: [] }];
const SIZES = [[1180, false], [700, false], [326, true], [240, true]] as const;
const node = (l: FlowLayout, id: string) => l.nodes.find((n) => n.id === id)!;
const byTop = (nodes: FlowNode[]) => [...nodes].sort((a, b) => a.slot.top - b.slot.top);

describe('flowLayout (v283 §5)', () => {
  it.each(SIZES)('at %i wide (top to bottom: %s) no two labels share room and nothing leaves the chart', (width, topDown) => {
    const l = flowLayout(SOURCE, BRANCHES, width, topDown);
    const columns = topDown ? [l.nodes] : (['source', 'branch', 'ending'] as const).map((k) => l.nodes.filter((n) => n.kind === k));
    for (const column of columns) {
      byTop(column).forEach((n, i, all) => { if (i) expect(n.slot.top).toBeGreaterThanOrEqual(all[i - 1].slot.bottom); });
    }
    for (const n of l.nodes) {
      expect(Math.min(n.x, n.y, n.text.x)).toBeGreaterThanOrEqual(0);
      expect(n.x + n.w).toBeLessThanOrEqual(width);
      expect(Math.max(n.y + n.h, n.slot.bottom)).toBeLessThanOrEqual(l.height);
      expect(n.text.room).toBeGreaterThan(60);
      if (n.kind === 'ending') expect(n.slot.bottom - n.slot.top).toBeGreaterThanOrEqual(topDown ? 44 : 40);
    }
  });

  it.each(SIZES)('at %i wide keeps one scale for every bar, and a single trade visible', (width, topDown) => {
    const l = flowLayout(SOURCE, BRANCHES, width, topDown);
    const thick = (id: string) => node(l, id).h;
    expect(thick('reached:tp2') / thick('reached:trail')).toBeCloseTo(170 / 120);
    expect(thick('not_reached') / thick('reached:tp2')).toBeCloseTo(855 / 170);
    expect(thick('reached:tp1_full')).toBe(2);
    expect(l.ribbons.map((r) => r.id).sort()).toEqual(l.nodes.filter((n) => n.kind !== 'source').map((n) => n.id).sort());
    expect(l.ribbons.every((r) => !r.d.includes('NaN'))).toBe(true);
  });

  it('reads from top to bottom on a phone: the branches that end first, then the one that goes on with its endings', () => {
    expect(byTop(flowLayout(SOURCE, BRANCHES, 326, true).nodes).map((n) => n.id)).toEqual([
      'source', 'not_reached', 'open_before', 'reached', 'reached:tp2', 'reached:trail', 'reached:floor', 'reached:tp1_full', 'reached:open']);
  });

  it('keeps the given order from left to right', () => {
    const l = flowLayout(SOURCE, BRANCHES, 1180, false);
    expect(byTop(l.nodes.filter((n) => n.kind === 'branch')).map((n) => n.id)).toEqual(['reached', 'not_reached', 'open_before']);
    expect(node(l, 'source').x).toBeLessThan(node(l, 'reached').x);
    expect(node(l, 'reached').x).toBeLessThan(node(l, 'reached:tp2').x);
  });

  it('colours an ending by its sign, and one without a value or at zero by neither', () => {
    const l = flowLayout(SOURCE, BRANCHES, 1180, false);
    expect(['tp2', 'floor', 'tp1_full', 'open'].map((id) => node(l, `reached:${id}`).tone)).toEqual(['pos', 'neg', 'muted', 'muted']);
  });

  it('leaves out a branch without trades and copes with a book where nothing was reached', () => {
    const l = flowLayout({ label: 'Filled', n: 3 }, [{ ...REACHED, n: 0, endings: [] }, { ...BRANCHES[1], n: 3 }], 700, false);
    expect(l.nodes.map((n) => n.id)).toEqual(['source', 'not_reached']);
  });
});

// render(over, phone) mounts Flow with SOURCE, BRANCHES, valueUnit "R against closing everything",
// label "Where filled trades ended up", format (v) => `${signed(v, 2)}R` and viewportStub(phone ? 'xs' : 'lg');
// shown(e) is the helper of ui/waterfall.spec.ts (text without the <title>)
describe('Flow (v283 §5)', () => {
  beforeEach(() => TestBed.resetTestingModule());

  it.each([false, true])('labels every stage with its count and every ending with its R (phone: %s)', (phone) => {
    const { el } = render({}, phone);
    const labels = [...el.querySelectorAll('text.node')].map(shown);
    expect(labels).toContain('Filled, 1,310');
    expect(labels).toContain('Did not reach it, 855');
    expect(labels).toContain('Second target, 170 +0.51R');
    expect(labels).toContain('Protected stop, 80 −0.33R');
    expect(labels).toContain('All closed at first target, 1 0.00R');
    expect(labels).toContain('Still open, 26');                       // no R yet: none is claimed
    expect(clean(el.querySelector('text.unit'))).toBe('R against closing everything');
  });

  it('shortens a label that has no room and keeps it whole in the title and the tooltip', () => {
    const long = { ...REACHED, endings: [end('x', 'A very long name for an ending nobody would choose', 400, 0.1)] };
    const { el, press, focus, tip } = render({ branches: [long, BRANCHES[1]] }, true);
    const text = [...el.querySelectorAll('text.node')].find((t) => shown(t).startsWith('A very'))!;
    expect(shown(text)).toContain('…');
    expect(text.querySelector('title')!.textContent).toContain('nobody would choose');
    focus('focus');
    press('End');
    expect(tip()).toContain('A very long name for an ending nobody would choose');
  });

  it('is one tab stop, read in the order it is drawn, with the share of all filled trades', () => {
    const { el, focus, press, tip } = render();
    expect(el.querySelectorAll('[tabindex="0"]')).toHaveLength(1);
    focus('focus');
    expect(tip()).toBe('Filled 1,310 trades');
    press('ArrowRight');
    expect(tip()).toBe('Reached first target 415 trades 31.7% of filled');
    press('End');
    expect(tip()).toBe('Open, not there yet 40 trades 3.1% of filled');
    press('Escape');
    expect(tip()).toBe('');
  });

  it('gives screen readers the same as a table', () => {
    const { el } = render();
    expect([...el.querySelectorAll('table.sr-only thead th')].map(clean)).toEqual(['Step', 'Trades', 'R against closing everything']);
    const rows = [...el.querySelectorAll('table.sr-only tbody tr')].map(clean);
    expect(rows[2]).toBe('Reached first target: Second target 170 +0.51R');
    expect(rows[6]).toBe('Reached first target: Still open 26 —');
  });

  it('draws nothing without trades', () =>
    expect(render({ source: { label: 'Filled', n: 0 }, branches: [] }).el.querySelector('svg, table')).toBeNull());
});
```

- [ ] **Step 2: Run it to see it fail**

Run the Angular spec command for `ui/flow`. Expected: a build error, no `./flow`.

- [ ] **Step 3: Implement**

`topDown = viewport.isPhone() || w() < 640`; `w = chartWidth(…, 640)`. Split `flowLayout` into one helper per direction. Nodes come
in reading order: source, then each branch followed by its endings; top to bottom, the branches without endings come first. A
bar is `max(2, n * k)` thick, `k` being one number for the whole drawing.

**Left to right.** `k = 230 / source.n`, bars 10 wide.

| Column | x | Slots |
|---|---|---|
| source | 0 | from y 24; label above the bar |
| branches | `0.3 * width` | 20 for the label above the bar, the bar, 14 of air; `room` up to the ending column |
| endings | `width − min(0.42 * width, 300)` | `max(40, bar + 8)`, the bar centred; label and count on the first line, value on the second, both right of the bar |

A ribbon is the curve of the mockup's `rib()`: as thick as its bar on both ends, leaving the parent in node order without gaps.
Trades without an ending leave the lower part of the parent bar without a ribbon.

**Top to bottom.** `k = 64 / source.n`. A trunk 64 wide at most runs down from the source, each row at least 44 high
(`max(44, bar + 12)`). A branch without endings peels off the trunk's right edge: a quarter turn
`M xr y0 Q xr yb, X yb V yb+t Q xr−t yb+t, xr−t y0 Z` into a bar at `X = 74`, 10 wide and `t` high, text at 92. What is left of the trunk is the
branch that goes on: its own row, its bar lying across the trunk but still reported as `h = n * k`, and its endings peel off it in the same way.
The trunk's straight pieces belong to the ribbon of the next node they lead to. The unit sits on a line of its own on top, the
source label under it.

Colours: `ink` `--text-secondary`, `muted` `--border-strong`, endings `--pos` / `--neg`, `muted` at 0 or without a value; ribbons the same at
opacity 0.3. Text `--text`, values `.num`, all at `--text-micro`. A label wider than `text.room` by `axisGutter([text]) − 8` is cut
with "…" and keeps its `<title>`.

Interaction by the pointer rules of V283-19, with `nearestMark` on x and y over the bar centres. Tooltip: title `label`; rows
`<n>` with `trades`, for all but the source `<share>%` (one decimal) with `of ` + the source's label in lower case, and for an ending with a
value `format(value)` with `valueUnit()`. `[sbDrawIn]="'flow:' + label()"`.

Gallery: a panel `Flow -- from one group to its endings` with the `SOURCE` and `BRANCHES` of Step 1.

- [ ] **Step 4: Run to see it pass**

Run the Angular spec command for `ui/flow`, `ui/svg-colour`, `ui/type-gates`, `ui/motion-home` and
`workspaces/gallery/gallery`, then `python scripts/dev/complexity_gate.py`. Expected: PASS; no new function at 15 or more.

- [ ] **Step 5: Look at it**

`npm --prefix frontend run build`, `python admin_ui.py`, then the gallery in the browser at 390 and 1440, themes `desk` and
`navy`: at 390 the ribbons turn out of one trunk from top to bottom and no text touches another; nothing scrolls sideways.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/flow.ts frontend/src/app/ui/flow.component.scss frontend/src/app/ui/flow.spec.ts frontend/src/app/ui/svg-colour.spec.ts frontend/src/app/workspaces/gallery/gallery.ts
git commit -m "feat(ui): flow chart from one group to its endings (v283)"
```

### Task V283-34: Execution, Exits: the steps, hold times and journal figures in words

**Model:** sonnet — pure functions with exact wording; each line says what a chart cannot, and none may overstate a count.

**Files:**
- Modify: `frontend/src/app/workspaces/analytics/tabs/execution.ts`, `execution.spec.ts` (exported functions only; the template does not change yet)

**Interfaces:**
- Consumes: `ExitStep`, `HoldHistogram`, `MoveKept`, `LosersAhead`, `AnalyticsExitQuality` (V283-13); `WaterfallStep` (V283-31); `MirroredBin`, `MirroredMedian` (V283-32); `num`, `signed` from `ui/format.ts`.
- Produces, in `execution.ts`, exported and pure (V283-34b draws them):

```ts
export const EXIT_STEP_LABELS: Readonly<Record<string, string>>;
export function holdLabel(minutes: number): string;
export function waterfallSteps(steps: readonly ExitStep[]): WaterfallStep[];          // an unknown id keeps its id as label
export function foldedLine(steps: readonly ExitStep[]): string | null;
export function unclearLine(unclear: AnalyticsExitQuality['exit_steps']['unclear'], total: number): string | null;
export function holdBins(hold: HoldHistogram): MirroredBin[];
export function medianMark(hold: HoldHistogram, side: 'winners' | 'losers'): MirroredMedian | null;
export function outsideLine(kept: MoveKept): string | null;
export function reachedLine(reached: LosersAhead['reached_1r']): string;
```

- [ ] **Step 1: Write the failing tests (`execution.spec.ts`)**

```ts
const step = (id: string, n: number, total_r: number, folded: ExitStep['folded'] = []): ExitStep =>
  ({ id, n, total_r, avg_r: total_r / n, folded });
const STEPS = [
  step('runner_tp2', 10, 30), step('runner_trail', 5, 5),
  step('other_gains', 2, 0.7, [{ id: 'tp1', n: 1, total_r: 0.5 }, { id: 'runner_be', n: 1, total_r: 0.2 }]),
  step('stop', 20, -20), step('other', 3, -0.3), step('other_losses', 1, -0.4, [{ id: 'timeout', n: 1, total_r: -0.4 }])];
const HOLD: HoldHistogram = {
  bins: [{ from_min: 4, to_min: 8, wins: 2, losses: 1, win_share: 66.7, loss_share: 50 },
         { from_min: 8, to_min: 16, wins: 1, losses: 1, win_share: 33.3, loss_share: 50 }],
  winners: { n: 3, median_min: 6 }, losers: { n: 2, median_min: 12 }, missing: 2 };
const KEPT: MoveKept = {
  bins: Array.from({ length: 10 }, (_, i) => ({ lo_pct: i * 10, hi_pct: i * 10 + 10, n: i })), n: 45, below: 1, above: 3, median: 0.71 };
const AHEAD: LosersAhead = {
  bins: [[0, 0.25, 9], [0.25, 0.5, 4], [0.5, 0.75, 3], [0.75, 1, 2], [1, 1.5, 1], [1.5, 2, 1], [2, null, 1]]
    .map(([from_r, to_r, n]) => ({ from_r: from_r!, to_r, n: n! })),
  n: 21, reached_1r: { n: 500, won: 430, lost: 55, other: 15 } };

describe('the exit steps in words (v283 §5)', () => {
  it('names every server id in plain words', () => {
    expect(waterfallSteps(['runner_tp2', 'runner_trail', 'runner_be', 'tp1', 'timeout', 'stop', 'scratch', 'reversed', 'other', 'other_gains', 'other_losses']
      .map((id) => step(id, 1, 1))).map((s) => s.label)).toEqual([
      'Second target', 'Trailing stop', 'Protected stop', 'First target', 'Ran out of time', 'Stop loss', 'Closed near zero',
      'Signal reversed', 'Reason unclear', 'Other gains', 'Other losses']);
    expect(waterfallSteps([step('brand_new', 2, 1)])).toEqual([{ label: 'brand_new', value: 1, n: 2 }]);
  });

  it('keeps the order of the server and sums to its net', () => {
    const steps = waterfallSteps(STEPS);
    expect(steps.map((s) => s.value)).toEqual([30, 5, 0.7, -20, -0.3, -0.4]);
    expect(steps.reduce((a, s) => a + s.value, 0)).toBeCloseTo(15);
  });

  it('says what the two folded steps hold', () => {
    expect(foldedLine(STEPS)).toBe('Other gains: First target +0.5R, Protected stop +0.2R. Other losses: Ran out of time −0.4R.');
    expect(foldedLine([STEPS[0]])).toBeNull();
  });

  it.each([
    [{ n: 610, no_reason: 271, unmapped: 339 }, 1894, '610 of 1,894 closed trades have no clear exit reason: 271 have no reason saved, and 339 have a saved reason this page cannot place.'],
    [{ n: 1, no_reason: 1, unmapped: 0 }, 9, '1 of 9 closed trades has no clear exit reason: 1 has no reason saved.'],
    [{ n: 4, no_reason: 0, unmapped: 4 }, 9, '4 of 9 closed trades have no clear exit reason: 4 have a saved reason this page cannot place.'],
    [{ n: 0, no_reason: 0, unmapped: 0 }, 9, null],
  ] as const)('splits the unclear exits and never calls them all unrecorded', (unclear, total, want) =>
    expect(unclearLine(unclear, total)).toBe(want));
});

describe('hold times (v283 §5)', () => {
  it.each([[0, '0 min'], [0.4, 'under 1 min'], [4, '4 min'], [41.5, '42 min'], [60, '1 h'], [64, '1.1 h'], [210, '3.5 h'], [512, '8.5 h'],
           [1024, '17 h'], [1440, '1 day'], [2048, '1.4 days'], [16384, '11 days']] as const)('%f minutes read %s', (m, text) =>
    expect(holdLabel(m)).toBe(text));

  it('gives every bin its share and its counts', () =>
    expect(holdBins(HOLD)[0]).toEqual({ label: '4 min', up: 66.7, down: 50, detail: '4 min to 8 min: 2 winners, 1 loser' }));

  it('places a median by the doubling scale', () => {
    expect(medianMark(HOLD, 'winners')).toEqual({ at: expect.closeTo(Math.log2(1.5)), label: 'Median 6 min' });
    expect(medianMark(HOLD, 'losers')!.at).toBeCloseTo(1 + Math.log2(1.5));
    const at = (m: number, from = 0) => medianMark({ ...HOLD, bins: [{ ...HOLD.bins[0], from_min: from, to_min: from ? 8 : 4 }], winners: { n: 1, median_min: m } }, 'winners')!.at;
    expect(at(2)).toBeCloseTo(0.5);                    // the first bin starts at 0 and is read evenly
    expect(at(8, 4)).toBe(1);                          // a rounded median on the last edge stays inside
    expect(medianMark({ ...HOLD, losers: { n: 0, median_min: null } }, 'losers')).toBeNull();
  });
});

describe('the two journal panels in words (v283 §5)', () => {
  it('counts what the end columns took in', () => {
    expect(outsideLine(KEPT)).toBe('4 trades outside 0 to 100% are counted in the end columns: 1 below, 3 above.');
    expect(outsideLine({ ...KEPT, below: 1, above: 0 })).toBe('1 trade outside 0 to 100% is counted in the end columns: 1 below, 0 above.');
    expect(outsideLine({ ...KEPT, below: 0, above: 0 })).toBeNull();
  });

  it('gives both sides of 1R, so losers alone never suggest an earlier exit', () => {
    expect(reachedLine(AHEAD.reached_1r)).toBe('Of all 500 trades that were at least 1R ahead at some point, 430 went on to win and 55 to lose; 15 ended as neither.');
    expect(reachedLine({ n: 2, won: 1, lost: 1, other: 0 })).toBe('Of all 2 trades that were at least 1R ahead at some point, 1 went on to win and 1 to lose.');
    expect(reachedLine({ n: 0, won: 0, lost: 0, other: 0 })).toBe('No trade here was 1R ahead at any point.');
  });
});
```

- [ ] **Step 2: Run them to see them fail**

Run the Angular spec command for `workspaces/analytics/tabs/execution`. Expected: a build error, `no exported member 'holdLabel'`.

- [ ] **Step 3: Implement**

- **`EXIT_STEP_LABELS`:** the eleven ids and names of Step 1.
- **Counts** go through `num(n, 0)`, singular at 1; R through `signed(v, 1) + 'R'`. `unclearLine` names only the parts above 0. `foldedLine` reads the server's `folded` lists in their order, gains first.
- **`holdLabel`:** minutes under 60 rounded; hours under 1440 and days from there, one decimal under 10 and none above, a trailing `.0` dropped, `1 day` in the singular; above 0 and under 1 reads `under 1 min`.
- **`medianMark`:** the bin with `from_min <= m < to_min`; `at` is its index plus `log2(m / from_min)`, or plus `m / to_min` in the bin that starts at 0; no such bin: the number of bins.

- [ ] **Step 4: Run to see it pass**

Run the Step 2 command, then `frontend/node_modules/.bin/tsc -p frontend/tsconfig.spec.json --noEmit`. Expected: PASS and no output.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/workspaces/analytics/tabs/execution.ts frontend/src/app/workspaces/analytics/tabs/execution.spec.ts
git commit -m "feat(analytics): exit steps, hold times and 1R figures in words (v283)"
```

### Task V283-34b: Execution, Exits: the tab

**Model:** sonnet — composition of finished charts and sentences; what stays, what goes and each panel's states are pinned.

**Files:**
- Modify: `frontend/src/app/workspaces/analytics/tabs/execution.ts`, `execution.component.scss`, `execution.spec.ts`, `tab-grid.spec.ts` (v278)
- Modify: `frontend/src/app/workspaces/analytics/analytics.loading.spec.ts`, `frontend/src/app/ui/async-coverage.spec.ts`
- Modify: `scripts/dev/admin_data_layer_timing.py`, `tests/dev/test_admin_data_layer_timing.py` (the `READY` selector waits for a chart this task removes)
- Modify: `tests/.audit-keep.toml` only if Step 3 deletes the test it names

**Interfaces:**
- Consumes: the functions of V283-34 and its test data `STEPS`, `HOLD`, `KEPT`, `AHEAD`; `sb-histogram` `orientation`, `tone` (V283-30); `sb-waterfall` `layout="auto"` (V283-31); `sb-mirrored-histogram` (V283-32); `<sb-caveat-line>` (V283-18); `store.exitQuality()`, `exitQualityError()`, `journal()`, `journalError()`, `activeFilterCount()`, `reload('exitQuality' | 'journal')`; `exclusionCaption(excursion)` of this file, unchanged.
- Produces: the Exits view. `exit_reasons`, `unmapped_reasons`, `hold_points` and `efficiency.bins` then have no reader in the client; V283-36 proves it.

Look: mockup `1-analytics-tabs.html`, `execTab` at lines 224 to 228, view `exits`. Its text "do not say which target or stop ended them" is
not copied: some of those trades do have a saved reason.

- [ ] **Step 1: Gate (B2, B8)**

```bash
git grep -n "sb-span-12\|sb-prose" frontend/src/styles.scss
git grep -ln "gridSpans\|GRID_TABS" frontend/src/app
```

Expected: both classes; `ui/testing/grid-spans.ts` and `tabs/tab-grid.spec.ts` among the files. Otherwise stop
`BLOCKED:` with the output.

- [ ] **Step 2: Write the failing tab tests (`execution.spec.ts`)**

`render(overrides, store)` keeps its stub, with `exit_steps: { steps: STEPS, net_r: 15, unclear: { n: 3, no_reason: 2, unmapped: 1 } }`,
`hold_histogram: HOLD`, `move_kept: KEPT`, `losers_ahead: AHEAD`, `n: 41` and `excursion: EXCURSION` added to `quality`,
`activeFilterCount: signal(0)` and `reload: vi.fn()` to the store; its second argument overrides store fields.

```ts
it('leads with the waterfall on the page ground, the caveat under it, then the charts, the verdict, overrides and journal', () => {
  const { el } = render();
  expect(gridSpans(el)).toEqual(['sb-span-12', 'sb-span-12', 'sb-span-12', 'sb-span-6', 'sb-span-6', 'sb-span-12', 'sb-span-12', 'sb-span-12']);
  const children = [...el.querySelector('.panels')!.children];
  expect(children[0].querySelector('sb-waterfall')).not.toBeNull();
  expect(children[0].matches('sb-panel') || children[0].querySelector('sb-panel') !== null).toBe(false);
  expect(children[1].textContent!.trim()).toBe(PERFORMANCE_CAVEAT);
  expect([...el.querySelectorAll('sb-panel-header h2')].map((h) => h.textContent!.trim())).toEqual([
    'How the result adds up', 'How long trades were held', 'How much of the move winners kept', 'How far losers were ahead first',
    'Execution verdict', 'Overrides vs engine', 'Journal']);
  expect(children[5].querySelector('.verdict')).not.toBeNull();
  expect(children[6].matches('sb-override-fidelity-panel')).toBe(true);
});

it('ends the waterfall at the net result and explains the unclear step right under it', () => {
  const { el } = render();
  const lead = el.querySelector('.lead')!;
  expect([...lead.querySelectorAll('table.sr-only tbody tr')].map(clean)).toContain('Net result +15.0R');
  expect([...lead.querySelectorAll('table.sr-only tbody tr')].map(clean)).toContain('Reason unclear −0.3R 3');
  expect(lead.textContent).toContain('3 of 41 closed trades have no clear exit reason: 2 have no reason saved, and 1 has a saved reason this page cannot place.');
  expect(lead.textContent).toContain('This view filters dates by the day a trade closed; Runner filters by the day it was filled.');
});

it('has replaced the old reasons, strips and efficiency chart, and keeps the verdict figures', () => {
  const { el } = render();
  expect(el.querySelector('sb-share-bar, sb-strip-plot')).toBeNull();
  expect(el.querySelector('.verdict')!.textContent).toContain('0.43');
  expect(el.querySelector('.verdict')!.textContent).toContain('0.48');
  expect([...el.querySelectorAll('sb-histogram .plot')]).toHaveLength(2);
});

it('shows both medians, the trades on each side and the ones without a usable time', () => {
  const panel = render().el.querySelector('sb-mirrored-histogram')!.closest('sb-panel')!;
  expect([...panel.querySelectorAll('text.median-name')].map(clean)).toEqual(['Median 6 min', 'Median 12 min']);
  expect(panel.textContent).toContain('3 winners and 2 losers.');
  expect(panel.textContent).toContain('2 trades have no usable open and close time and are not shown.');
});

it('gives both journal panels their trusted count and today\'s exclusion caption', () => {
  const { el } = render();
  const [kept, ahead] = [...el.querySelectorAll('sb-histogram')].map((h) => h.closest('sb-panel')!);
  const caption = '340 of 591 trades; 240 short holds on daily bars excluded; 11 without excursion figures';
  expect([kept.querySelector('.n')!.textContent, ahead.querySelector('.n')!.textContent]).toEqual(['N=45', 'N=21']);
  for (const panel of [kept, ahead]) expect(panel.querySelector('.caption')!.textContent!.trim()).toBe(caption);
  expect(kept.textContent).toContain('The median winner kept 71% of its best profit.');
  expect(kept.textContent).toContain('4 trades outside 0 to 100%');
  expect(ahead.textContent).toContain('430 went on to win and 55 to lose');
  expect([...ahead.querySelectorAll('table.sr-only tbody th')].map(clean)).toEqual(['0–0.25R', '0.25–0.5R', '0.5–0.75R', '0.75–1R', '1–1.5R', '1.5–2R', '2R or more']);
});

it('says so when one side is missing', () => {
  const side = { n: 0, median_min: null };
  const { el } = render({
    hold_histogram: { ...HOLD, losers: side, bins: HOLD.bins.map((b) => ({ ...b, losses: 0, loss_share: 0 })) },
    move_kept: { ...KEPT, n: 0, below: 0, above: 0, median: null, bins: KEPT.bins.map((b) => ({ ...b, n: 0 })) },
    losers_ahead: { ...AHEAD, n: 0, bins: AHEAD.bins.map((b) => ({ ...b, n: 0 })) },
  });
  expect(el.textContent).toContain('No losers in this result.');
  expect(el.textContent).toContain('No winning trade here has price data that can be trusted.');
  expect(el.textContent).toContain('No losing trade here has price data that can be trusted.');
  expect(el.querySelector('sb-histogram')).toBeNull();
  expect(el.textContent).toContain('Of all 500 trades');                    // the winners' side stays visible
});

it('waits with one skeleton a panel, and retries each body on its own', () => {
  expect(render({}, { exitQuality: signal(null), journal: signal(null) }).el.querySelectorAll('sb-async .skeleton')).toHaveLength(6);
  TestBed.resetTestingModule();
  const { el, store } = render({}, { exitQuality: signal(null), exitQualityError: signal('The admin is not responding.') });
  expect(el.querySelectorAll('button.retry')).toHaveLength(5);
  el.querySelector<HTMLButtonElement>('button.retry')!.click();
  expect(store.reload).toHaveBeenCalledExactlyOnceWith('exitQuality');
});

it('keeps the charts while a refetch has failed', () =>
  expect(render({}, { exitQualityError: signal('down') }).el.querySelectorAll('sb-waterfall, sb-mirrored-histogram, sb-histogram')).toHaveLength(4));

it('an empty result says to widen the filters and draws no zeros', () => {
  const none = { exit_steps: { steps: [], net_r: 0, unclear: { n: 0, no_reason: 0, unmapped: 0 } }, n: 0 };
  const { el } = render(none, { activeFilterCount: signal(1) });
  expect(el.querySelector('sb-waterfall, sb-mirrored-histogram, sb-histogram')).toBeNull();
  expect(el.textContent).toContain('Widen the filters to see more trades.');
});

it('puts the paper basis in every new hint and gives no advice', () => {
  const { el, fixture } = render();
  const hints = fixture.debugElement.queryAll(By.directive(Hint)).map((d) => d.componentInstance as Hint);
  for (const title of ['How the result adds up', 'How long trades were held', 'How much of the move winners kept', 'How far losers were ahead first']) {
    expect(hints.find((h) => h.label() === `${title} definition`)!.text(), title).toContain(PERFORMANCE_CAVEAT);
  }
  const charts = [...el.querySelector('.panels')!.children].slice(0, 5).map((c) => c.textContent).join(' ');
  expect(charts).not.toMatch(/proven|should|too early|too late|unrecorded|not recorded/i);
});
```

- [ ] **Step 3: Move the pins**

| File | Change |
|---|---|
| `execution.spec.ts` | delete 'leads with the four-number verdict…', 'keeps unrecorded exits visible…', 'names the hold axis…', 'mounts Overrides…', 'captions the Exit efficiency panel…' (Step 2 replaces each); the caption tests without an excursion block (now `render({ excursion: undefined })`) or with an empty one look at `sb-histogram`'s panel and still expect no `.caption`; the `exclusionCaption` tests and both verdict hint tests stay. The breakpoint test: delete it if the stylesheet has no width query after v278, with its line in `tests/.audit-keep.toml` |
| `tab-grid.spec.ts` | the first-panel row for `execution` goes (the lead is no panel; Step 2 pins it); it stays in `GRID_TABS` |
| `analytics.loading.spec.ts` | the `exits` row: 6 panels |
| `async-coverage.spec.ts` | `tabs/execution.ts` moves from `ANALYTICS_PANELS` to `FETCHING`: every panel now retries through `sb-async` |
| `test_admin_data_layer_timing.py` | the test below |

```python
def test_exits_is_ready_only_with_a_real_step_and_the_override_panel():
    """The waterfall's net bar is drawn even for no steps, so the selector asks for another bar."""
    assert t.READY["analytics-exits"] == ("sb-execution-tab:has(sb-waterfall rect.bar:not([data-tone=total])) "
                                          "sb-override-fidelity-panel :is(dl.tiles, .empty)")
```

- [ ] **Step 4: Run them to see them fail**

Run the Angular spec command for `workspaces/analytics/tabs/execution`, and
`python scripts/dev/testrun.py file tests/dev/test_admin_data_layer_timing.py`.
Expected: FAIL (no waterfall, no caveat; the old selector).

- [ ] **Step 5: Implement**

- **Template:** `<div class="panels sb-grid-12">` with the eight children of Step 2: `<section class="lead sb-span-12">` (an `sb-panel-header` without a panel, as `edge-pays.ts` has), `<sb-caveat-line class="sb-span-12">`, `sb-panel`s with spans 12, 6, 6, 12 (verdict), `<sb-override-fidelity-panel class="sb-span-12">`, journal 12. The dl, its figures and the digest lines keep their markup.
- **States:** one computed `qualityAsync` from `asyncInputs` over `exitQuality` / `exitQualityError` feeds the `sb-async` (`shape="panel"`) of the four charts, empty when `exit_steps.steps` is empty, with the empty copy of `tabs/tickers.ts`. The verdict takes the same inputs with `[empty]="false"`, so it keeps its dashes. The journal has its own over `journal` / `journalError`, empty when `digest` is empty ("No journal notes yet", "Notes appear here once closed trades are reviewed.").
- **Waterfall:** `unit="Total R"`, `totalLabel="Net result"`, `layout="auto"`, format `signed(v, 1) + 'R'`.
- **Sub-lines (`p.sub`):** lead `Total R gained and lost by how trades closed, ending at the net result.`; then `foldedLine`, `unclearLine(unclear, body.n)` and the date sentence, each a `p.note` when there is one. Hold `Share of winners (above) and losers (below) by time held. Each step doubles the time. <n> winners and <n> losers.`, then, with `missing` above 0, the sentence Step 2 pins. Kept `Share of the best profit still there at the exit.` plus the median sentence. Losers `Losing trades by the best profit they showed before they closed.` plus `reachedLine`. Counts through `num(n, 0)`, singular at 1.
- **Charts:** hold `unit="% of each side"`, `label="Time held, winners and losers"`; kept `orientation="columns"`, `tone="pos"`, unit `Winning trades`, labels `0–10%`; losers the same with `tone="neg"`, unit `Losing trades`, labels as pinned. With `n` 0 the chart gives way to the sentence of Step 2, while `reachedLine` and the caption stay.
- **Hints:** what the panel counts; kept and losers also say that only trades measured on intraday bars or held two days or more count; then `PERFORMANCE_CAVEAT`.
- **Delete** `exitReasonSegments`, `holdGroups`, `efficiencyBins`, the hand-written pending branches and the imports of `ShareBar`, `StripPlot`, `PanelError`. SCSS: `.lead { min-width: 0; }` without a box; `.sub`, `.note` in `var(--text-muted)` at `var(--text-table)`.
- **`admin_data_layer_timing.py`:** the selector of Step 3.

- [ ] **Step 6: Run the touched specs and the type check**

Run the Step 4 commands plus the Angular spec command for `workspaces/analytics/tabs/tab-grid`, `workspaces/analytics/analytics`,
`workspaces/analytics/analytics.loading`, `workspaces/analytics/analytics.swap`, `ui/async-coverage`, `ui/headings`, `ui/title-usage`
and `ui/type-gates`, then `frontend/node_modules/.bin/tsc -p frontend/tsconfig.spec.json --noEmit`. Expected: PASS and no output.

- [ ] **Step 7: Look at it in the browser**

With the local instance of V283-1 rebuilt (`npm --prefix frontend run build`, `python admin_ui.py`), for `desk` and `navy`:
`node frontend/scripts/layout-audit.mjs --only /insights/analytics --widths 390,640,768,1023,1024,1440 --theme <theme>`.
Expected: exit 0. Look at `?tab=execution`: rows at 1023, columns at 1024, every step named in full at both; at 390 the two medians are
readable and nothing scrolls sideways; the net equals Overview's total R for the same filters to one decimal.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/app/workspaces/analytics frontend/src/app/ui/async-coverage.spec.ts
git add scripts/dev/admin_data_layer_timing.py tests/dev/test_admin_data_layer_timing.py tests/.audit-keep.toml
git commit -m "feat(analytics): Exits adds up to the net result, with hold times and both sides of 1R (v283)"
```

### Task V283-35: Execution, Runner

**Model:** sonnet — one lead replaces two panels; the sentence may not claim more than the range allows, and no trade may vanish.

**Files:**
- Modify: `frontend/src/app/workspaces/analytics/tabs/partials.ts`, `partials.component.scss`, `partials.spec.ts`, `tab-grid.spec.ts` (v278)
- Modify: `frontend/src/app/workspaces/analytics/tabs/partials.fixture.ts` (two named ranges for the tests)
- Modify: `frontend/src/app/workspaces/analytics/analytics.loading.spec.ts`, `frontend/src/app/ui/async-coverage.spec.ts`

**Interfaces:**
- Consumes: `sb-flow`, `FlowBranch` (V283-33); `<sb-caveat-line>` (V283-18); `RunnerFlow`, `HoldOn`, `LikelyRange` and `AnalyticsPartials.flow` / `hold_on` (V283-13), filled by V283-11; `store.partials()`, `partialsError()`, `activeFilterCount()`, `reload('partials')`; `rText(v)` of this file (two decimals, no sign on a zero).
- Produces, in `partials.ts`, exported and pure:

```ts
export function holdOnSentence(h: HoldOn): string;
export function holdOnNote(h: HoldOn): string | null;          // trades the range leaves out
export function flowBranches(f: RunnerFlow): FlowBranch[];
export function flowSubline(f: RunnerFlow): string;
```

`hold_on` covers closed remainders only. It leaves out trades closed in full at the first target, so its N can be below the N of the tiles
"Runner beat all-out" and "Mean runner ΔR": that is right, and no test expects them to agree. `payload.funnel` has no reader after
this task; the key stays on the server.

Look: mockup `1-analytics-tabs.html`, `execTab` at line 229, view `runner`.

- [ ] **Step 1: Gate (B2, B8)**

```bash
git grep -n "sb-span-12\|sb-prose" frontend/src/styles.scss
git grep -ln "gridSpans\|GRID_TABS" frontend/src/app
```

Expected: both classes; `ui/testing/grid-spans.ts` and `tabs/tab-grid.spec.ts` among the files. Otherwise stop
`BLOCKED:` with the output.

- [ ] **Step 2: Write the failing tests of the pure functions (`partials.spec.ts`)**

In the fixture: `export const RANGE_CLEAR: LikelyRange = { lo: 0.01, hi: 0.12, n: 405, excluded: 0, weeks: 21, quality: 'ok' };` and
`export const RANGE_CROSSING: LikelyRange = { ...RANGE_CLEAR, lo: -0.02 };`.

```ts
const HOLD: HoldOn = { n: 405, actual_r: 1.84, all_out_r: 1.79, avg_diff: 0.05, range: RANGE_CROSSING };
const START = 'Over 405 trades whose remainder has closed, holding on averaged +1.84R. In a simulation, closing everything at the '
  + 'first target averaged +1.79R. The average difference was +0.05R';

describe('holdOnSentence (v283 §5)', () => {
  it.each([
    ['a range across zero', RANGE_CROSSING, `${START}, likely between −0.02R and +0.12R: no clear difference.`],
    ['a range that touches zero', { ...RANGE_CLEAR, lo: 0 }, `${START}, likely between 0.00R and +0.12R: no clear difference.`],
    ['a range above zero', RANGE_CLEAR, `${START}, likely between +0.01R and +0.12R.`],
    ['a range below zero', { ...RANGE_CLEAR, lo: -0.3, hi: -0.1 }, `${START}, likely between −0.30R and −0.10R.`],
    ['a rough range', { ...RANGE_CROSSING, weeks: 12, quality: 'rough' }, `${START}, roughly between −0.02R and +0.12R: no clear difference.`],
    ['no range', { ...RANGE_CLEAR, lo: null, hi: null, quality: 'none' }, `${START}. There are too few trades or weeks for a likely range yet.`],
  ] as const)('%s', (_, range, want) => expect(holdOnSentence({ ...HOLD, range })).toBe(want));

  it('counts one trade as one, and never turns a range into advice', () => {
    expect(holdOnSentence({ ...HOLD, n: 1 })).toMatch(/^Over 1 trade whose remainder has closed, /);
    expect(holdOnSentence({ ...HOLD, range: RANGE_CLEAR })).not.toMatch(/better|pays|worth|should|proven/i);
  });

  it('counts the trades the range leaves out', () => {
    expect(holdOnNote(HOLD)).toBeNull();
    expect(holdOnNote({ ...HOLD, range: { ...RANGE_CLEAR, excluded: 2 } })).toBe('2 trades have no fill date and are left out of the range.');
    expect(holdOnNote({ ...HOLD, range: { ...RANGE_CLEAR, excluded: 1 } })).toBe('1 trade has no fill date and is left out of the range.');
  });
});

describe('the flow (v283 §5)', () => {
  const FLOW = PARTIALS_FIXTURE.flow;

  it('puts every filled trade on one branch, with those still open before the target on their own', () => {
    const branches = flowBranches(FLOW);
    expect(branches.map((b) => [b.id, b.label, b.n, b.tone])).toEqual([
      ['reached', 'Reached first target', 6, 'ink'], ['not_reached', 'Did not reach it', 1, 'muted'], ['open_before', 'Open, not there yet', 1, 'muted']]);
    expect(branches.reduce((a, b) => a + b.n, 0)).toBe(FLOW.filled);
    expect(branches[1].endings.length + branches[2].endings.length).toBe(0);
  });

  it('names each ending and passes its R on, unknown staying unknown', () => {
    const ids = ['tp2', 'trail', 'floor', 'time', 'manual', 'no_tp2', 'tp1_full', 'open'] as const;
    const all = { ...FLOW, reached: 8, endings: ids.map((id) => ({ id, n: 1, r_n: 0, vs_all_out: null })) };
    expect(flowBranches(all)[0].endings.map((e) => e.label)).toEqual(['Second target', 'Trailing stop', 'Protected stop', 'Ran out of time',
      'Closed by hand', 'No second target set', 'All closed at first target', 'Still open']);
    expect(flowBranches(FLOW)[0].endings.map((e) => e.value)).toEqual([1, 0.5, -0.33, 0.25, 0.2, null]);
  });

  it('leaves out a branch without trades', () =>
    expect(flowBranches({ ...FLOW, filled: 2, open_before: 0, not_reached: 2, reached: 0, endings: [] }).map((b) => b.id)).toEqual(['not_reached']));

  it('says what an ending is worth as evidence, and where trades without one went', () => {
    const base = 'Where 8 filled trades ended up. R compares each ending with closing everything at the first target. '
      + 'An ending is known only afterwards, so a single branch is no basis for a rule.';
    expect(flowSubline(FLOW)).toBe(base);
    expect(flowSubline({ ...FLOW, unmapped: 17, unreadable: 1 })).toBe(`${base} 18 trades reached the first target but have no ending this page can name.`);
    expect(flowSubline({ ...FLOW, filled: 1, unmapped: 1 })).toBe(
      base.replace('8 filled trades', '1 filled trade') + ' 1 trade reached the first target but has no ending this page can name.');
  });
});
```

- [ ] **Step 3: Write the failing tab tests (same file)**

`render(payload, error, over)` gains `activeFilterCount: signal(0)` and `reload: vi.fn()` in its store stub and returns the stub.

```ts
it('leads with the sentence and the flow on the page ground, then the caveat, the figures and the panels that stay', () => {
  const { el } = render(PARTIALS_FIXTURE);
  const order = ['.lead sb-panel-header', '.lead p.say', '.lead sb-flow', 'sb-caveat-line', '.kpis', '.panels'].map((s) => el.querySelector(s)!);
  for (let i = 1; i < order.length; i += 1) {
    expect(order[i - 1].compareDocumentPosition(order[i]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  }
  expect(el.querySelector('.lead')!.closest('sb-panel')).toBeNull();
  expect(el.querySelector('.lead sb-panel')).toBeNull();
  expect([...el.querySelectorAll('sb-panel-header h2')].map((h) => h.textContent!.trim())).toEqual([
    'Holding on after the first target', 'Runner endings', 'TP2 ladder', 'Split what-if', 'Giveback', 'Hold times', 'Breakdown']);
  expect(gridSpans(el)).toEqual(['sb-span-12', 'sb-span-6', 'sb-span-6', 'sb-span-12', 'sb-span-12', 'sb-span-12']);
});

it('has dropped the funnel and the runner waterfall', () => {
  const { el } = render(PARTIALS_FIXTURE);
  expect(el.querySelector('sb-waterfall')).toBeNull();
  expect(el.textContent).not.toMatch(/Funnel|Does the runner pay/);
});

it('says by which day it filters, and that Exits differs', () =>
  expect(render(PARTIALS_FIXTURE).el.querySelector('.lead')!.textContent)
    .toContain('This view filters dates by the day a trade was filled; Exits filters by the day it closed.'));

it('reads the flow with its R unit and every branch', () => {
  const flow = render(PARTIALS_FIXTURE).el.querySelector('sb-flow')!;
  expect(clean(flow.querySelector('text.unit'))).toBe('R against closing everything');
  expect([...flow.querySelectorAll('table.sr-only tbody tr')].map(clean)).toContain('Reached first target: Protected stop 1 −0.33R');
  expect([...flow.querySelectorAll('table.sr-only tbody tr')].map(clean)).toContain('Open, not there yet 1 —');
});

it('without a closed remainder says so and still draws the flow', () => {
  const { el } = render({ ...PARTIALS_FIXTURE, hold_on: null });
  expect(el.querySelector('p.say')!.textContent!.trim()).toBe('No trade here has closed its remainder yet, so there is nothing to compare.');
  expect(el.querySelector('sb-flow svg')).not.toBeNull();
});

it('filled trades that never reached the target keep their flow; the runner figures give way to one empty state', () => {
  const { el } = render({ ...PARTIALS_FIXTURE, hold_on: null, population: { filled: 3, partial: 0, unreadable: 0 },
    flow: { filled: 3, open_before: 1, not_reached: 2, reached: 0, endings: [], unmapped: 0, unreadable: 0 } });
  expect(el.querySelector('sb-flow svg')).not.toBeNull();
  expect(el.querySelectorAll('sb-empty-state')).toHaveLength(1);
  expect(el.querySelector('sb-stat-tile, .panels')).toBeNull();
});

it('a filter without a filled trade draws nothing and says to widen it', () => {
  const none = { ...PARTIALS_FIXTURE, n: 0, hold_on: null, population: { filled: 0, partial: 0, unreadable: 0 },
    flow: { filled: 0, open_before: 0, not_reached: 0, reached: 0, endings: [], unmapped: 0, unreadable: 0 } };
  const { el } = render(none, null, { activeFilterCount: signal(1) });
  expect(el.querySelector('sb-flow, .kpis')).toBeNull();
  expect(el.textContent).toContain('Widen the filters to see more trades.');
});

it('waits with a skeleton, retries its own body, and keeps the page while a refetch has failed', () => {
  expect(render(null).el.querySelectorAll('sb-async .skeleton')).toHaveLength(1);
  TestBed.resetTestingModule();
  const { el, store } = render(null, 'The admin is not responding.');
  el.querySelector<HTMLButtonElement>('button.retry')!.click();
  expect(store.reload).toHaveBeenCalledExactlyOnceWith('partials');
  TestBed.resetTestingModule();
  expect(render(PARTIALS_FIXTURE, 'down').el.querySelector('sb-flow svg')).not.toBeNull();
});

it('shows the caveat in every state', () => {
  for (const payload of [null, PARTIALS_FIXTURE]) {
    TestBed.resetTestingModule();
    expect(render(payload).el.textContent).toContain(PERFORMANCE_CAVEAT);
  }
});
```

- [ ] **Step 4: Move the pins**

| File | Change |
|---|---|
| `partials.spec.ts` | delete the `funnelRows` and `runnerWaterfall` tests and imports; the hint test checks `Holding on after the first target`, `TP2 ladder` and `Split what-if`; 'no (i) button' counts **seven** titles; 'renders every panel from one payload' drops `sb-waterfall` and its unit line and adds `sb-flow`; 'shows the empty state…' and 'shows its own error…' go (Step 3); 'keeps every half panel paired' becomes: first panel holds `sb-runner-endings`, fourth holds `sb-histogram`, spans as in Step 3; the breakpoint test goes if v278 left no width query |
| `tab-grid.spec.ts` | the first-panel row for `partials` goes; it stays in `GRID_TABS` |
| `analytics.loading.spec.ts` | new row `execution` / `runner` / `sb-partials-tab` / 1 panel; `partialsError` joins `ERRORS` |
| `async-coverage.spec.ts` | `'workspaces/analytics/tabs/partials.ts'` joins `FETCHING` |

Every other test of the file stays, among them the seven-column breakdown, Runner endings and its measured zeros, giveback, ladder, split and `rText`.

- [ ] **Step 5: Run it to see it fail**

Run the Angular spec command for `workspaces/analytics/tabs/partials`. Expected: a build error, `no exported member 'holdOnSentence'`.

- [ ] **Step 6: Implement**

- **Template:** one `sb-async` (`shape="panel"`) fed by `asyncInputs` over `partials` / `partialsError`, as `tabs/tickers.ts` does, empty when `flow.filled` is 0 with that tab's empty copy (`emptyWhen`: "A trade appears here once it is filled."). Inside: `<section class="lead">`; then, with `population.partial` above 0, `.kpis`, `.panels.sb-grid-12` with the six remaining panels unchanged, and the footer; otherwise today's `sb-empty-state`. Exactly one `<sb-caveat-line />` is drawn in every state: under the lead when there is a body, else above the `sb-async`.
- **Lead:** `sb-panel-header` with `[titleTip]="true"`, `[n]="p.hold_on?.n ?? null"` and the hint below; `p.say` with `holdOnSentence` or the no-remainder sentence; `p.sub` with `flowSubline`; `sb-flow` with `[source]="{ label: 'Filled', n: p.flow.filled }"`, `valueUnit="R against closing everything"`, `label="Where filled trades ended up"`, `[format]="rFmt"`; `p.note` lines: `holdOnNote` when there is one, the date sentence.
- **Hint:** "Each trade's own result against closing all of it at the first target, which is simulated. Trades closed in full at the first target had nothing left to hold and are not in the average. The likely range is a 95% range that keeps trades filled in the same week together; it needs 20 trades and 8 weeks. The R beside an ending averages its trades whose prices are known." then `PERFORMANCE_CAVEAT`.
- **Sentence:** R through `rText`, so a figure that rounds to zero has no sign. "no clear difference" is decided on the unrounded `lo <= 0 && hi >= 0`; `likely` with quality `ok`, `roughly` with `rough`; quality `none` or a null bound gives the last sentence.
- **`flowBranches`:** order reached, not reached, open before; a branch with `n` 0 is left out; endings keep the server's order, `value` is `vs_all_out`.
- **Delete** `STAGES`, `funnelRows`, `runnerWaterfall`, `funnel`, `waterfall`, `runnerPayHint` and the imports `Waterfall`, `WaterfallStep`, `PanelError`. Update the file's header comment.
- SCSS: `:host` keeps its grid and gap; the content of the `sb-async` takes the same stack (`display: grid; gap: var(--section-gap)` on a wrapping `div.stack`, `minmax(0, 1fr)`). `.say` in `var(--text)` at `var(--text-body)`, capped with `sb-prose`; `.sub`, `.note` in `var(--text-muted)` at `var(--text-table)`.

- [ ] **Step 7: Run the touched specs, the type check and the proof**

Run the Step 5 command plus the Angular spec command for `workspaces/analytics/tabs/tab-grid`, `workspaces/analytics/tabs/runner-endings`,
`workspaces/analytics/analytics`, `workspaces/analytics/analytics.loading`, `stores/analytics.partials`, `ui/async-coverage`, `ui/headings`,
`ui/title-usage` and `ui/type-gates`, then `frontend/node_modules/.bin/tsc -p frontend/tsconfig.spec.json --noEmit`. Expected: PASS and no output.
`python scripts/dev/testrun.py file tests/dev/test_admin_data_layer_timing.py`: `0 failed` (the runner selector waits for `.kpis`, which stays).
`git grep -nE "funnelRows|runnerWaterfall|Does the runner pay" -- frontend/src` prints nothing.

- [ ] **Step 8: Look at it in the browser**

With the local instance rebuilt, for `desk` and `navy`:
`node frontend/scripts/layout-audit.mjs --only /insights/analytics --widths 390,640,768,1023,1024,1440 --theme <theme>`.
Expected: exit 0. Look at `?tab=execution&view=runner`: at 390 the flow runs from top to bottom and every ending has its own line; at 1440 the
counts of the three branches add up to the filled trades; the old funnel's "Hit TP1" may differ from "Reached first target" by the few
trades that opened at or past the target.

- [ ] **Step 9: Commit**

```bash
git add frontend/src/app/workspaces/analytics frontend/src/app/ui/async-coverage.spec.ts
git commit -m "feat(analytics): Runner leads with holding on against closing out, and a flow to every ending (v283)"
```
