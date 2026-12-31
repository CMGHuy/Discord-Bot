# v277 — Trading desk, release 3, part 9: the axis face, the candle cap, the equity line, the chart toolbar

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-16-v277-trading-desk-design-system-design.md](../specs/2026-12-16-v277-trading-desk-design-system-design.md) (§3.3, and "Brief-time corrections, release 3", items 3, 14 and 15)
**Index:** [2026-12-16-v277-trading-desk-3-bar-charts_0-index.md](2026-12-16-v277-trading-desk-3-bar-charts_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff bind every task here.

Tasks V277-69, V277-70, V277-70b, V277-71. The first three run in that order (waves 2, 3 and 4): they share `chart-theme.*` and `equity-candles.*`, and V277-69 follows V277-68, which added `chart1`/`chart2` to the palette. V277-71 is in wave 5 and needs none of them. V277-69 puts every canvas axis figure in the mono face and lifts three canvas labels to the text floor. V277-70 holds a candle body to 12px, and keeps the Dashboard's equity figures on the range that was asked for now that a wide chart shows more than that range. V277-70b draws an equity chart with fewer than twelve loaded candles as a line. V277-71 rebuilds the chart toolbar from the shared button and segmented control; V277-71b (part 10) then puts the equity chart's controls on it.

Commands run from the worktree root. The narrow frontend run is
`node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include <spec path relative to frontend/>` (several `--include`s allowed). Never `cd frontend`; never the full suite. Releases 1 and 2 and V277-68 edited several of the files below: find code by symbol, never by a line number, and keep every edit those tasks made that this task does not name.

# Phase 41: what the canvas charts draw

### Task V277-69: Axis figures in the mono font; chart text floors

**Model:** sonnet — one shared theme option that reaches every canvas chart, and three label sizes with a rounding trap at fractional pixel ratios.

Correction 15: every LightweightCharts chart sets `layout.fontFamily` to the resolved `--font-mono`. `chartOptions()` is the one place, because `applyChartTheme()` spreads it and `TradeChart` applies it directly. Three labels drawn on the canvas carry their own size literals, below release 1's 12.5px floor (`TICK_FALLBACK_PX`): the legend falls back to 13, the fill marker to 11, and the vertical line's label is always 11, whatever the reader's text size. The words on the canvas (legend, fill markers, "Recording started") stay in `--font-sans`: correction 15 is about axis figures.

**Files:**
- Modify: `frontend/src/app/ui/chart/chart-theme.ts`, `frontend/src/app/ui/chart/chart-theme.spec.ts`
- Modify: `frontend/src/app/ui/chart/primitives/legend-primitive.ts`, `frontend/src/app/ui/chart/primitives/legend-primitive.spec.ts`
- Modify: `frontend/src/app/ui/chart/primitives/marker-primitive.ts`, `frontend/src/app/ui/chart/primitives/marker-primitive.spec.ts`
- Modify: `frontend/src/app/ui/chart/primitives/vline-primitive.ts`, `frontend/src/app/ui/chart/primitives/vline-primitive.spec.ts`

**Interfaces:**
- Consumes: `themedToken(name: string): string`, `tokenPx(name: string, fallback: number): number`, `TICK_FALLBACK_PX = 12.5` (all exported by `chart-theme.ts`); `ChartPalette` with `chart1`/`chart2` (V277-68); `resolveToken` (test helper).
- Produces: `chartFontFamily(): string`; `chartOptions(palette).layout.fontFamily`. `LABEL_PX` leaves `vline-primitive.ts`. The `LABEL_PX = 14` in `marker-primitive.ts` stays: it is the spacing of stacked labels, not a text size.

- [ ] **Step 1: Write the failing tests**

`chart-theme.spec.ts`: add `chartFontFamily` to the import from `./chart-theme`, and above `describe('SVG_CHART_TOKENS (v246 §A3)', …)` add:

```ts
describe('the axis face (v277 §3.3)', () => {
  afterEach(() => vi.restoreAllMocks());

  it('sets the axis figures in the mono face, resolved, on every themed chart', () => {
    expect(chartFontFamily()).toBe(resolveToken('--font-mono'));
    expect(chartFontFamily()).not.toContain('var(');
    expect(chartOptions(chartPalette()).layout?.fontFamily).toBe(chartFontFamily());
    const { chart, applied } = recordingChart();
    applyChartTheme(chart);
    expect(applied[0].layout?.fontFamily).toBe(chartFontFamily());
  });

  it('falls back to the generic mono face, never the library default, when the token is missing', () => {
    vi.spyOn(console, 'warn').mockImplementation(() => {});
    const real = window.getComputedStyle.bind(window);
    vi.spyOn(window, 'getComputedStyle').mockImplementation((el, pseudo) => {
      const style = real(el, pseudo);
      return { getPropertyValue: (name: string) => (name === '--font-mono' ? '' : style.getPropertyValue(name)) } as CSSStyleDeclaration;
    });
    expect(chartFontFamily()).toBe('monospace');
  });
});
```

`legend-primitive.spec.ts`: import `TICK_FALLBACK_PX` from `'../chart-theme'`; `recordingContext()` returns `{ context, fills, strokes, font: () => context.font }`; above `describe('LegendPrimitive.setPalette (v225)', …)` add:

```ts
describe('LegendPrimitive text size (v277 §3.3)', () => {
  it('writes its lines at the micro floor when the token cannot be resolved', () => {
    // jsdom resolves no var() font-size, so this is the fallback path.
    const legend = new LegendPrimitive({} as never, ['AAPL']);
    expect(draw(legend).font()).toMatch(new RegExp(`^${TICK_FALLBACK_PX}px `));
  });
});
```

`marker-primitive.spec.ts`: import `TICK_FALLBACK_PX` from `'../chart-theme'`, and above `it('honours a label offset (stacked or below the bar)', …)` add:

```ts
  it('writes the label at the micro floor when the token cannot be resolved (v277 §3.3)', () => {
    const { context } = setup({ ...SPEC, text: 'BUY 100.00' });
    expect(context.font).toMatch(new RegExp(`^${TICK_FALLBACK_PX}px `));
  });
```

`vline-primitive.spec.ts`: import `afterEach` from `vitest` and `TICK_FALLBACK_PX` from `'../chart-theme'`. The helper becomes `function draw(primitive: VLinePrimitive, width = 400, ratio = 2)` and passes `horizontalPixelRatio: ratio, verticalPixelRatio: ratio`. At the top of `describe('VLinePrimitive', …)` add:

```ts
  afterEach(() => vi.restoreAllMocks());

  it.each([1, 1.3, 2, 3])('writes its label at the micro floor in CSS px at pixel ratio %s (v277 §3.3)', (ratio) => {
    const { primitive } = attach(100);
    primitive.setLine(SPEC as never);
    expect(parseFloat(draw(primitive, 400, ratio).font) / ratio).toBeCloseTo(TICK_FALLBACK_PX, 5);
  });

  it('sizes its label from --text-micro, so the text-size control reaches it', () => {
    const real = window.getComputedStyle.bind(window);
    vi.spyOn(window, 'getComputedStyle').mockImplementation((el, pseudo) =>
      el instanceof HTMLElement && el.style.fontSize === 'var(--text-micro)'
        ? ({ fontSize: '19px' } as CSSStyleDeclaration) : real(el, pseudo));
    const { primitive } = attach(100);
    primitive.setLine(SPEC as never);
    expect(draw(primitive).font).toMatch(/^38px /);
  });
```

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/chart/chart-theme.spec.ts --include "src/app/ui/chart/primitives/*.spec.ts"`
Expected: FAIL — `chart-theme` has no exported member `chartFontFamily`.

- [ ] **Step 3: Implement**

`chart-theme.ts`, directly below `TICK_FALLBACK_PX` (not above it: a spec counts every `themedToken(` between `chartPalette` and that constant):

```ts
/** The axis figures' face (v277 §3.3, correction 15): `--font-mono` resolved to its family list,
 *  because a canvas takes no `var()`. The generic face when the token is missing, never the
 *  library's own default. */
export function chartFontFamily(): string {
  return themedToken('--font-mono') || 'monospace';
}
```

and in `chartOptions()`'s `layout`, below `fontSize`, add `fontFamily: chartFontFamily(),`.

The primitives:

- `legend-primitive.ts`: import `TICK_FALLBACK_PX` beside `tokenPx`; `tokenPx('--text-table', 13)` becomes `tokenPx('--text-table', TICK_FALLBACK_PX)`.
- `marker-primitive.ts`: import `TICK_FALLBACK_PX`; `tokenPx('--text-micro', 11)` becomes `tokenPx('--text-micro', TICK_FALLBACK_PX)`.
- `vline-primitive.ts`: the import becomes `import { TICK_FALLBACK_PX, token, tokenPx } from '../chart-theme';`, `const LABEL_PX = 11;` goes, and the `context.font` line becomes:

```ts
      // Not rounded: a rounded bitmap size can land under the 12.5px floor.
      context.font = `${tokenPx('--text-micro', TICK_FALLBACK_PX) * verticalPixelRatio}px ${family}`;
```

- [ ] **Step 4: Run the tests and the grep**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/chart/chart-theme.spec.ts --include "src/app/ui/chart/primitives/*.spec.ts" --include src/app/ui/chart/trade-chart.spec.ts --include src/app/ui/chart/time-series.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/workspaces/dashboard/panels/equity-candles.spec.ts`
Expected: PASS, 0 failed.

Run: `git grep -nE "tokenPx\('[^']+', [0-9]|LABEL_PX = 11" -- frontend/src/app/ui/chart ':!*.spec.ts'`
Expected: nothing.

- [ ] **Step 5: Look at it**

An open trade's chart, the Dashboard's equity chart and Analytics → Overview's pair, at 390, 768 and 1440 in both themes, after a hard reload: the price and date labels are in the same mono face as the tables, none is cut at the axis edge, and "Recording started" is no smaller than the axis labels. If the first paint shows a fallback face and the next repaint corrects it, that is the font loading; if it stays wrong, stop and report it.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/chart/chart-theme.ts frontend/src/app/ui/chart/chart-theme.spec.ts frontend/src/app/ui/chart/primitives/legend-primitive.ts frontend/src/app/ui/chart/primitives/legend-primitive.spec.ts frontend/src/app/ui/chart/primitives/marker-primitive.ts frontend/src/app/ui/chart/primitives/marker-primitive.spec.ts frontend/src/app/ui/chart/primitives/vline-primitive.ts frontend/src/app/ui/chart/primitives/vline-primitive.spec.ts
git commit -m "feat(v277): chart axis figures in the mono font, canvas labels at the text floor (V277-69)"
```

### Task V277-70: Candle bodies at most 12px

**Model:** sonnet — a library option on three charts, and on one of them the figures and the auto interval must stop trusting the visible window.

Correction 14: every candle chart caps the body at 12px through the library's `maxBarSpacing`. lightweight-charts 5.2.1 declares it (`HorzScaleOptions.maxBarSpacing: number`, default `0` = no cap).

The cap has one consequence the equity chart must absorb. Today a preset sets the visible range to exactly its own candles, however few, and everything else reads that range: the readout, the baseline, and v181's rule that fewer than 15 visible candles step the interval finer. With the cap, a 1,100px chart always shows at least 78 candles. Without a change, "Today" would open on 78 daily candles, never step down to the hours, and print the equity change of 78 days. So the chart remembers the span a preset asked for, and judges that span until a hand moves the chart. After a hand moves it, the visible window counts again, as today.

What does change for the reader: a short span has its neighbouring candles beside it, and zooming in by hand stops at the cap, so on a wide chart a zoom no longer steps to a finer interval; the Interval control does. Stepping coarser past 250 candles is untouched.

**Files:**
- Modify: `frontend/src/app/ui/chart/chart-theme.ts`, `frontend/src/app/ui/chart/chart-theme.spec.ts`
- Modify: `frontend/src/app/ui/chart/price-pane.ts`, `frontend/src/app/ui/chart/trade-chart.spec.ts`
- Modify: `frontend/src/app/ui/chart/time-series.ts`, `frontend/src/app/ui/chart/time-series.spec.ts`
- Modify: `frontend/src/app/workspaces/dashboard/panels/equity-candles.model.ts`, `frontend/src/app/workspaces/dashboard/panels/equity-candles.model.spec.ts` (two span helpers; not in the ledger row, no other task of this wave touches them)
- Modify: `frontend/src/app/workspaces/dashboard/panels/equity-candles.ts`, `frontend/src/app/workspaces/dashboard/panels/equity-candles.spec.ts`

**Interfaces:**
- Consumes: `WallSpan`, `wallSpan(candles, tf)`, `wallSeconds`, `TF_SECONDS` (`equity-candles.model.ts`); `inWindowCandles`, `targetLogicalRange` (existing).
- Produces: `CANDLE_BODY_MAX_PX = 12`; `CANDLE_MAX_BAR_SPACING = 14`; `candleTimeScale(): Pick<HorzScaleOptions, 'maxBarSpacing'>`, i.e. `{ maxBarSpacing: number }`; `askedSpan(shown: readonly EquityCandle[], candles: readonly EquityCandle[], tf: EquityTimeframe): WallSpan | null`; `candlesInSpan(span: WallSpan, candles: readonly EquityCandle[], tf: EquityTimeframe): EquityCandle[]`.

- [ ] **Step 1: Check the installed library**

Run: `grep '"version"' frontend/node_modules/lightweight-charts/package.json; grep -n "maxBarSpacing: number" frontend/node_modules/lightweight-charts/dist/typings.d.ts`
Expected: a 5.2.x version and one line. If the second command prints nothing, stop: return `BLOCKED: the installed lightweight-charts <version> has no maxBarSpacing`.

- [ ] **Step 2: Write the failing tests**

`chart-theme.spec.ts`: import `CANDLE_BODY_MAX_PX`, `CANDLE_MAX_BAR_SPACING` and `candleTimeScale`, and below `describe('the axis face (v277 §3.3)', …)` add:

```ts
describe('the candle cap (v277 §3.3)', () => {
  /** The installed library's own body-width function, so an upgrade that changes it fails here. */
  function libraryBodyWidth(): (barSpacing: number, pixelRatio: number) => number {
    const library = readFileSync(
      join(process.cwd(), 'node_modules/lightweight-charts/dist/lightweight-charts.development.mjs'), 'utf8');
    const start = library.indexOf('function optimalCandlestickWidth(');
    expect(start, 'lightweight-charts no longer has optimalCandlestickWidth').toBeGreaterThan(-1);
    const source = library.slice(start, library.indexOf('\n}', start) + 2);
    return new Function(`${source}\nreturn optimalCandlestickWidth;`)() as (barSpacing: number, pixelRatio: number) => number;
  }

  it('keeps a body at 12px or less at every pixel ratio, and is the widest whole spacing that does', () => {
    const width = libraryBodyWidth();
    const widest = (spacing: number) =>
      Math.max(...Array.from({ length: 301 }, (_, i) => 1 + i / 100).map((ratio) => width(spacing, ratio) / ratio));
    expect(CANDLE_BODY_MAX_PX).toBe(12);
    expect(widest(CANDLE_MAX_BAR_SPACING)).toBeLessThanOrEqual(CANDLE_BODY_MAX_PX);
    expect(widest(CANDLE_MAX_BAR_SPACING + 1)).toBeGreaterThan(CANDLE_BODY_MAX_PX);
  });

  it('is an option the installed library has, uncapped by default, and a theme pass keeps it', () => {
    const element = document.createElement('div');
    document.body.appendChild(element);
    const chart = createChart(element, { width: 1100, height: 200 });
    try {
      expect(chart.options().timeScale.maxBarSpacing, 'the installed lightweight-charts lacks maxBarSpacing').toBe(0);
      chart.applyOptions({ timeScale: candleTimeScale() });
      applyChartTheme(chart);
      expect(chart.options().timeScale.maxBarSpacing).toBe(CANDLE_MAX_BAR_SPACING);
    } finally {
      chart.remove();
      element.remove();
    }
  });
});
```

`trade-chart.spec.ts`: import `CANDLE_MAX_BAR_SPACING` beside `chartPalette`, and in `describe('TradeChart follows the theme (v225)', …)` add:

```ts
  it('caps the candles at 12px, before and after a flip (v277 §3.3)', async () => {
    const fixture = await mounted();
    const cap = () => fixture.componentInstance['chart']!.options().timeScale.maxBarSpacing;
    expect(cap()).toBe(CANDLE_MAX_BAR_SPACING);
    await flip(fixture, 'navy');
    expect(cap()).toBe(CANDLE_MAX_BAR_SPACING);
  });
```

`time-series.spec.ts`: import `CANDLE_MAX_BAR_SPACING` from `'./chart-theme'`, and below `it('rebuilds only the series when the kind changes', …)` add:

```ts
  it('caps candle bodies only: a curve still spans the plot, and the cap follows the kind (v277 §3.3)', () => {
    const fixture = mount('area', EQUITY);
    const cap = () => inside(fixture).chart!.options().timeScale.maxBarSpacing;
    expect(cap()).toBe(0);
    set(fixture, 'points', CANDLES);
    set(fixture, 'kind', 'candles');
    expect(cap()).toBe(CANDLE_MAX_BAR_SPACING);
    set(fixture, 'kind', 'baseline');
    expect(cap()).toBe(0);
  });
```

`equity-candles.model.spec.ts`: import `askedSpan` and `candlesInSpan`, and above `describe('equity candles model', …)` add:

```ts
describe('the span a preset asked for (v277 §3.3)', () => {
  const days = ['2026-10-14', '2026-10-15', '2026-10-16'].map((t) => candle({ t }));

  it('covers the asked buckets, and nothing for no buckets', () => {
    const span = askedSpan(days.slice(0, 2), days, '1D')!;
    expect(candlesInSpan(span, days, '1D').map((c) => c.t)).toEqual(['2026-10-14', '2026-10-15']);
    expect(askedSpan([], days, '1D')).toBeNull();
  });

  it('stays open at the newest candle, so the next bucket recorded belongs to it', () => {
    const span = askedSpan(days.slice(1), days, '1D')!;
    const grown = [...days, candle({ t: '2026-10-17' })];
    expect(candlesInSpan(span, grown, '1D').map((c) => c.t)).toEqual(['2026-10-15', '2026-10-16', '2026-10-17']);
  });

  it('finds the same days on another timeframe', () => {
    const span = askedSpan([days[1]], days, '1D')!;
    const hours = ['2026-10-14T20:00:00+02:00', '2026-10-15T00:00:00+02:00', '2026-10-15T20:00:00+02:00', '2026-10-16T00:00:00+02:00']
      .map((t) => candle({ t }));
    expect(candlesInSpan(span, hours, '4H').map((c) => c.t)).toEqual([hours[1].t, hours[2].t]);
    // A week holds the day, whichever weekday it starts on.
    expect(candlesInSpan(span, [candle({ t: '2026-10-05' }), candle({ t: '2026-10-12' })], '1W').map((c) => c.t)).toEqual(['2026-10-12']);
  });
});
```

`equity-candles.spec.ts`: import `CANDLE_MAX_BAR_SPACING` beside `chartPalette`. In `describe('two-way scope link (v181 §1)', …)`, above `it('pages in older history before moving to a window that opens before it', …)`, add:

```ts
    describe('a preset narrower than the capped chart (v277 §3.3)', () => {
      const shown = (fixture: { componentInstance: EquityCandles }) => fixture.componentInstance['inWindow']().map((c) => c.t);
      const asked = (fixture: ReturnType<typeof render>['fixture'], window: TimeWindow | null, seq = 1) => {
        fixture.componentRef.setInput('target', { window, seq });
        fixture.detectChanges();
      };
      const RECORDED = { recording_since: '2026-08-01T00:00:00Z' };

      it('reads out the span asked for, not the neighbours the 12px cap leaves on screen', () => {
        const { fixture } = render(response(dailyCandles(40)));
        asked(fixture, SEP_3_TO_6);
        linked(fixture).programmatic = true;
        at(fixture, 0, 39);
        expect(shown(fixture)).toEqual(['2026-09-03', '2026-09-04', '2026-09-05']);
      });

      it('reads out what is on screen once a hand moves the chart, and reports that window', () => {
        const { fixture } = render(response(dailyCandles(40)));
        asked(fixture, SEP_3_TO_6);
        const seen = emitted(fixture);
        userGesture(fixture);
        at(fixture, 9.6, 29.4);
        expect(shown(fixture)).toHaveLength(20);
        expect(seen).toEqual([{ from: '2026-09-10T22:00:00.000Z', to: '2026-09-30T22:00:00.000Z' }]);
      });

      it('steps a one-day preset down to the hours without a range event, and keeps judging that day', () => {
        const { fixture, stub } = render(response(dailyCandles(31), RECORDED));
        asked(fixture, W('2026-09-30T22:00:00.000Z', '2026-10-01T22:00:00.000Z'));
        expect(stub.calls.tf).toEqual(['4H']);
        const fourHours = hourlyCandles(24).filter((_, i) => i % 4 === 0);
        stub.data.set(response(fourHours, { tf: '4H', ...RECORDED }));
        fixture.detectChanges();
        expect(stub.calls.tf).toEqual(['4H', '1H']);
        stub.data.set(response(hourlyCandles(24), { tf: '1H', ...RECORDED }));
        fixture.detectChanges();
        expect(stub.calls.tf).toEqual(['4H', '1H']);
        expect(shown(fixture)).toHaveLength(24);
      });

      it('counts a candle recorded after the preset was applied', () => {
        const { fixture, stub } = render(response(dailyCandles(40)));
        asked(fixture, W('2026-10-07T22:00:00.000Z', '2026-10-10T22:00:00.000Z'));
        expect(shown(fixture)).toEqual(['2026-10-08', '2026-10-09', '2026-10-10']);
        stub.data.set(response(dailyCandles(41)));
        fixture.detectChanges();
        expect(shown(fixture)).toEqual(['2026-10-08', '2026-10-09', '2026-10-10', '2026-10-11']);
      });

      it('forgets the span for all history and for an interval picked by hand', () => {
        const { fixture, stub } = render(response(dailyCandles(40)));
        asked(fixture, SEP_3_TO_6);
        asked(fixture, null, 2);
        at(fixture, 0, 39);
        expect(shown(fixture)).toHaveLength(40);
        asked(fixture, SEP_3_TO_6, 3);
        fixture.componentInstance['onTimeframe']('1W');
        stub.data.set(response(['2026-08-31', '2026-09-07', '2026-09-14'].map((t) => candle(t)), { tf: '1W' }));
        fixture.detectChanges();
        at(fixture, 0, 2);
        expect(shown(fixture)).toEqual(['2026-08-31', '2026-09-07', '2026-09-14']);
      });
    });
```

and in `describe('sb-equity-candles on the shared chart theme (v246 §A3)', …)`:

```ts
  it('caps the candles at 12px through a refetch and a theme flip (v277 §3.3)', async () => {
    const { fixture, stub } = render(response(dailyCandles(40)));
    const cap = () => inner(fixture).chart.options().timeScale.maxBarSpacing;
    expect(cap()).toBe(CANDLE_MAX_BAR_SPACING);
    stub.data.set(response(hourlyCandles(30), { tf: '1H' }));
    fixture.detectChanges();
    expect(cap()).toBe(CANDLE_MAX_BAR_SPACING);
    TestBed.inject(ThemeService).set('navy');
    fixture.detectChanges();
    await fixture.whenStable();
    expect(cap()).toBe(CANDLE_MAX_BAR_SPACING);
  });
```

- [ ] **Step 3: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/chart/chart-theme.spec.ts --include src/app/workspaces/dashboard/panels/equity-candles.model.spec.ts`
Expected: FAIL — `chart-theme` has no exported member `CANDLE_MAX_BAR_SPACING`; `equity-candles.model` has no exported member `askedSpan`.

- [ ] **Step 4: Add the cap**

`chart-theme.ts`: add `HorzScaleOptions` to the type import from `lightweight-charts`, and above `/* -- v246 §A3: one chart theme …` add:

```ts
/** v277 §3.3: a candle body is never wider than this, in CSS px. */
export const CANDLE_BODY_MAX_PX = 12;

/** The bar spacing that holds a body to `CANDLE_BODY_MAX_PX`. lightweight-charts draws a body at
 *  about 81% of its bar spacing here (11.4px at 14, before it rounds down to device pixels), so 14
 *  is the widest whole spacing that stays under the cap at every pixel ratio; at 15 a body is 12.2px. */
export const CANDLE_MAX_BAR_SPACING = 14;

/** Time-scale options for a chart that draws candles; every `CandlestickSeries` is added with them. */
export function candleTimeScale(): Pick<HorzScaleOptions, 'maxBarSpacing'> {
  return { maxBarSpacing: CANDLE_MAX_BAR_SPACING };
}
```

`chartOptions()` does not set it, so a theme flip leaves it in place and a chart without candles has no cap.

`price-pane.ts` (the trade, ticker and fullscreen charts): import `candleTimeScale`; in `createPricePane`, directly above `const candles = chart.addSeries(`, add `chart.applyOptions({ timeScale: candleTimeScale() });`.

`time-series.ts`: import `candleTimeScale`; in `build()`, below `this.series = addSeries(this.chart, kind);`, add:

```ts
    // 0 is the library's "no cap": a curve of few points still spans the plot.
    this.chart.applyOptions({ timeScale: kind === 'candles' ? candleTimeScale() : { maxBarSpacing: 0 } });
```

`equity-candles.ts`: import `candleTimeScale`; in `timeScaleOptions()`, below `fixLeftEdge: true,`, add `...candleTimeScale(),`.

- [ ] **Step 5: Judge the span that was asked for**

`equity-candles.model.ts`, above the comment of `chartRangeFor`:

```ts
/** The span a preset asked for. One that reaches the newest candle stays open at its end, so the
 *  next bucket to be recorded still belongs to it. */
export function askedSpan(
  shown: readonly EquityCandle[],
  candles: readonly EquityCandle[],
  tf: EquityTimeframe,
): WallSpan | null {
  const span = wallSpan(shown, tf);
  return span && shown.at(-1) === candles.at(-1) ? { ...span, to: Number.POSITIVE_INFINITY } : span;
}

/** The candles whose bucket meets `span`, on whatever timeframe they are. */
export function candlesInSpan(
  span: WallSpan,
  candles: readonly EquityCandle[],
  tf: EquityTimeframe,
): EquityCandle[] {
  return candles.filter((candle) => {
    const start = wallSeconds(candle.t, tf);
    return start < span.to && start + TF_SECONDS[tf] > span.from;
  });
}
```

`equity-candles.ts` (import `askedSpan` and `candlesInSpan` from the model):

1. Below `readonly visible`, add:

```ts
  /** The span the last preset asked for, until a hand moves the chart (v277 §3.3). The 12px body cap
   *  makes a wide chart show candles on either side of a short span, so the figures and the auto
   *  timeframe judge the span, not everything on screen. */
  private readonly asked = signal<WallSpan | null>(null);
```

2. `inWindow` keeps its comment and becomes:

```ts
  protected readonly inWindow = computed(() => {
    const asked = this.asked();
    const tf = this.store.data()?.tf;
    return asked && tf ? candlesInSpan(asked, this.candles(), tf) : inWindowCandles(this.visible(), this.candles());
  });
```

3. Above `moveProgrammatically` add:

```ts
  /** A range change the partner made, not one this component made. */
  private movedByHand(): boolean {
    return !this.programmatic && this.gesture;
  }
```

   In `reportUserRange`, the guard `if (this.programmatic || !this.gesture || range === null || !tf) return;` becomes `if (!this.movedByHand() || range === null || !tf) return;`. In `onVisibleRange`, the first statement becomes `if (range !== null && this.movedByHand()) this.asked.set(null);`, above `this.visible.set(range);`.

4. In `applyTarget`, the last statement becomes:

```ts
    this.asked.set(range && askedSpan(inWindowCandles(range, this.candles()), this.candles(), data.tf));
    this.moveProgrammatically(() => this.moveTo(range, target.window !== null));
    // A capped chart may not move at all, so no range event would come to step the timeframe.
    if (this.asked()) this.autoTimeframe();
```

5. In `fitWhenVisible`, below `this.pendingSpan = null;` (its last statement), add:

```ts
    if (!restore) this.asked.set(null);
    else if (this.asked()) this.autoTimeframe();
```

   A fit after an interval or basis picked by hand forgets the span; a restore after an automatic step keeps it and may step once more.

6. The comment of `autoTimeframe` gains the sentence "The 12px body cap keeps a wide chart above 15 candles, so by hand the finer step is reached on a narrow plot only; a preset reaches it through `asked`."

- [ ] **Step 6: Run the tests**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/chart/chart-theme.spec.ts --include src/app/ui/chart/time-series.spec.ts --include src/app/ui/chart/trade-chart.spec.ts --include "src/app/workspaces/dashboard/panels/*.spec.ts" --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/workspaces/analytics/tabs/overview.spec.ts`
Expected: PASS, 0 failed.

Run: `git grep -n "CandlestickSeries, {\|addSeries(CandlestickSeries\|    CandlestickSeries,$" -- frontend/src/app ':!*.spec.ts'`
Expected: `price-pane.ts`, `time-series.ts` and `equity-candles.ts` only; a fourth caller needs `candleTimeScale()` too.

- [ ] **Step 7: Look at it**

At 390, 768 and 1440, both themes:
- Dashboard, "Today": the chart is on 1H (or the finest interval with candles), and the readout's change is today's, not the visible window's. Then 1M: the readout matches the preset, the newest candle is at the right edge, and a drag switches the readout to what is on screen.
- An open trade and a ticker page: bodies are at most 12px, and a young ticker's few candles sit together instead of stretching.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/app/ui/chart/chart-theme.ts frontend/src/app/ui/chart/chart-theme.spec.ts frontend/src/app/ui/chart/price-pane.ts frontend/src/app/ui/chart/trade-chart.spec.ts frontend/src/app/ui/chart/time-series.ts frontend/src/app/ui/chart/time-series.spec.ts frontend/src/app/workspaces/dashboard/panels/equity-candles.model.ts frontend/src/app/workspaces/dashboard/panels/equity-candles.model.spec.ts frontend/src/app/workspaces/dashboard/panels/equity-candles.ts frontend/src/app/workspaces/dashboard/panels/equity-candles.spec.ts
git commit -m "feat(v277): candle bodies at most 12px; the equity figures stay on the range asked for (V277-70)"
```

### Task V277-70b: An equity range under 12 candles draws as a line

**Model:** sonnet — a series swap inside a chart whose viewport, preset target, seam and baseline must all survive it.

Correction 14: on the equity chart only, on every interval, fewer than 12 candles draw as a line. The count is the set loaded for the interval (flat candles are already dropped from it), not the visible window, and the shape changes only when data loads, never under a pan. The rule and its constant live in `equity-candles.model.ts` (v278 gate A13). The line is a line of closes in `--accent`, as Overview's equity curve is; the amber rule of V277-68 is about price charts, and this is not one. A line has no body to cap, so its few points span the plot. The hover readout still prints the candle's open, high, low and close.

**Files:**
- Modify: `frontend/src/app/workspaces/dashboard/panels/equity-candles.model.ts`, `frontend/src/app/workspaces/dashboard/panels/equity-candles.model.spec.ts`
- Modify: `frontend/src/app/workspaces/dashboard/panels/equity-candles.ts`, `frontend/src/app/workspaces/dashboard/panels/equity-candles.spec.ts`

**Interfaces:**
- Consumes: `candleTimeScale()`, `CANDLE_MAX_BAR_SPACING` and the `asked` span (V277-70); `BaselinePrimitive`, `VLinePrimitive`.
- Produces: `EQUITY_LINE_BELOW = 12`; `drawsAsLine(candleCount: number): boolean`; `toLineData(candles: readonly CandlestickData<Time>[]): LineData<Time>[]`. In `EquityCandles`, `series` is `ISeriesApi<SeriesType> | null` and `line: boolean` says which shape is on the chart.

- [ ] **Step 1: Write the failing tests**

`equity-candles.model.spec.ts`: import `EQUITY_LINE_BELOW`, `drawsAsLine` and `toLineData`, and above `describe('the span a preset asked for (v277 §3.3)', …)` add:

```ts
describe('few candles draw as a line (v277 §3.3)', () => {
  it('is a line from 1 to 11 candles, candles from 12, and neither for none', () => {
    expect(EQUITY_LINE_BELOW).toBe(12);
    expect([0, 1, 11, 12, 200].map(drawsAsLine)).toEqual([false, true, true, false, false]);
  });

  it('keeps every bar\'s time and close, the repeated fall-back hour included', () => {
    const bars = toSeriesData(
      [candle({ t: '2026-10-25T02:00:00+02:00', c: 1 }), candle({ t: '2026-10-25T02:00:00+01:00', c: 2, approx: true })], '1H', COLORS);
    expect(toLineData(bars)).toEqual([{ time: bars[0].time, value: 1 }, { time: bars[1].time, value: 2 }]);
    expect(bars[1].time).toBe((bars[0].time as number) + 1);
    expect(toLineData([])).toEqual([]);
  });
});
```

`equity-candles.spec.ts`: add `SeriesType` to the type import from `lightweight-charts`, and above `describe('sb-equity-candles on the shared chart theme (v246 §A3)', …)` add:

```ts
describe('sb-equity-candles draws few candles as a line (v277 §3.3)', () => {
  type Inner = { chart: IChartApi; series: ISeriesApi<SeriesType> };
  const inner = (fixture: { componentInstance: EquityCandles }) => fixture.componentInstance as unknown as Inner;
  const kind = (fixture: { componentInstance: EquityCandles }) => inner(fixture).series.seriesType();
  const cap = (fixture: { componentInstance: EquityCandles }) => inner(fixture).chart.options().timeScale.maxBarSpacing;
  const load = (r: ReturnType<typeof render>, candles: EquityCandle[], over: Partial<EquityCandlesResponse> = {}) => {
    r.stub.data.set(response(candles, over));
    r.fixture.detectChanges();
  };
  let widthSpy: ReturnType<typeof vi.spyOn>;
  beforeEach(() => {
    widthSpy = vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockImplementation(() => 600);
  });
  afterEach(() => {
    widthSpy.mockRestore();
    delete document.documentElement.dataset['theme'];
  });

  it('draws 11 loaded candles as a line of closes over the whole plot, and 12 as capped candles', () => {
    const { fixture } = render(response(dailyCandles(11)));
    expect(kind(fixture)).toBe('Line');
    expect(inner(fixture).series.data().map((row) => (row as { value: number }).value)).toEqual(Array(11).fill(110));
    expect(inner(fixture).series.options()).toMatchObject({ color: token('--accent'), priceLineVisible: false });
    expect(cap(fixture)).toBe(0);
    TestBed.resetTestingModule();
    const full = render(response(dailyCandles(12))).fixture;
    expect(kind(full)).toBe('Candlestick');
    expect(cap(full)).toBe(CANDLE_MAX_BAR_SPACING);
  });

  it('holds on every interval, and counts drawn candles: a flat one is none', () => {
    const r = render(response(hourlyCandles(5), { tf: '1H' }));
    expect(kind(r.fixture)).toBe('Line');
    load(r, dailyCandles(40));
    expect(kind(r.fixture)).toBe('Candlestick');
    const flat = candle('2026-10-30', { o: 100, h: 100, l: 100, c: 100, change: 0, change_pct: 0 });
    load(r, [...dailyCandles(11), flat], { tf: '1W' });
    expect(kind(r.fixture)).toBe('Line');
  });

  it('marks a single candle as a point', () => {
    const r = render(response(dailyCandles(1)));
    expect(inner(r.fixture).series.options()).toMatchObject({ pointMarkersVisible: true });
    load(r, dailyCandles(2));
    expect(inner(r.fixture).series.options()).toMatchObject({ pointMarkersVisible: false });
  });

  it('never swaps while the window moves, however few candles it shows', () => {
    const { fixture } = render(response(dailyCandles(40)));
    const before = inner(fixture).series;
    userGesture(fixture);
    at(fixture, 30, 33);
    expect(inner(fixture).series).toBe(before);
    expect(kind(fixture)).toBe('Candlestick');
  });

  it('keeps the shape when a load lands mid-pan, and swaps on the next one', () => {
    const r = render(response(dailyCandles(11)));
    linked(r.fixture).gesture = true;
    load(r, dailyCandles(40));
    expect(kind(r.fixture)).toBe('Line');
    expect(inner(r.fixture).series.data()).toHaveLength(40);
    linked(r.fixture).gesture = false;
    load(r, dailyCandles(41));
    expect(kind(r.fixture)).toBe('Candlestick');
  });

  it('keeps the seam, the baseline and the readout across a swap, and leaves one series', () => {
    const r = render(response(MIXED));
    expect(kind(r.fixture)).toBe('Line');
    expect(r.fixture.componentInstance['seam']?.current()?.time).toBe('2026-10-20');
    const attached = vi.spyOn(inner(r.fixture).chart, 'removeSeries');
    load(r, [...dailyCandles(20).map((c) => ({ ...c, approx: true })), candle('2026-10-20')]);
    expect(attached).toHaveBeenCalledTimes(1);
    expect(kind(r.fixture)).toBe('Candlestick');
    expect(r.fixture.componentInstance['seam']?.current()?.time).toBe('2026-10-20');
    r.fixture.componentInstance['onCrosshair']({ logical: 20 });
    r.fixture.detectChanges();
    expect(readout(r.el)[0]).toBe('Oct 20, 2026');
    r.fixture.componentInstance['onCrosshair']({});
    at(r.fixture, 0, 20);
    expect(r.fixture.componentInstance['baseline']?.current()?.value).toBe(100);
  });

  it('lands the preset again after a swap on the same interval', () => {
    const r = render(response(dailyCandles(11)));
    r.fixture.componentRef.setInput('target', { window: SEP_3_TO_6, seq: 1 });
    r.fixture.detectChanges();
    const move = vi.spyOn(linkScale(r.fixture), 'setVisibleLogicalRange');
    load(r, dailyCandles(12));
    expect(kind(r.fixture)).toBe('Candlestick');
    expect(move).toHaveBeenCalledTimes(1);
    expect(r.fixture.componentInstance['inWindow']().map((c) => c.t)).toEqual(['2026-09-03', '2026-09-04', '2026-09-05']);
  });

  it('follows the theme and the phone rule as a line', async () => {
    const isPhone = signal(true);
    const { fixture } = render(response(dailyCandles(5)), null, [{ provide: ViewportService, useValue: {
      isPhone, isNarrow: signal(true), viewport: signal('xs'), listboxSelect: signal(false) } }]);
    expect(inner(fixture).series.options()).toMatchObject({ lastValueVisible: false });
    const style = document.createElement('style');
    style.textContent = ':root[data-theme="navy"]{--accent:#123456}';
    document.head.appendChild(style);
    try {
      TestBed.inject(ThemeService).set('navy');
      fixture.detectChanges();
      await fixture.whenStable();
      expect(inner(fixture).series.options()).toMatchObject({ color: '#123456' });
      expect(cap(fixture)).toBe(0);
    } finally {
      style.remove();
    }
  });
});
```

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include "src/app/workspaces/dashboard/panels/equity-candles*.spec.ts"`
Expected: FAIL — `equity-candles.model` has no exported member `EQUITY_LINE_BELOW`.

- [ ] **Step 3: The rule**

`equity-candles.model.ts`: add `LineData` to the type import from `lightweight-charts`, and below `toSeriesData` add:

```ts
/** v277 §3.3: with fewer loaded candles than this the equity chart draws a line. */
export const EQUITY_LINE_BELOW = 12;

/** Counted on the candles loaded for the interval, never on the visible window. */
export function drawsAsLine(candleCount: number): boolean {
  return candleCount > 0 && candleCount < EQUITY_LINE_BELOW;
}

/** The same bars as a line of closes, at the same times. */
export function toLineData(candles: readonly CandlestickData<Time>[]): LineData<Time>[] {
  return candles.map(({ time, close }) => ({ time, value: close }));
}
```

- [ ] **Step 4: The swap**

`equity-candles.ts`: import `LineSeries` and `SeriesType` from `lightweight-charts`, `drawsAsLine` and `toLineData` from the model.

1. Below `candleSeriesColors` add:

```ts
/** The line that stands in for fewer than twelve candles, in the ink every equity curve uses. */
function lineSeriesColors(palette: ChartPalette) {
  return { color: palette.accent, lineWidth: 2 } as const;
}
```

2. `timeScaleOptions(data: EquityCandlesResponse | null, line: boolean)`; its last entry `...candleTimeScale(),` becomes:

```ts
    // A line has no body to cap: its few points span the plot (0 = no cap).
    ...(line ? { maxBarSpacing: 0 } : candleTimeScale()),
```

   Its callers in `create()` and `restyle()` pass `this.line` as the second argument.

3. The `series` field becomes:

```ts
  private series: ISeriesApi<SeriesType> | null = null;
  /** v277 §3.3: the series on the chart is the line, not the candles. */
  private line = false;
```

4. In `create()`, the `chart.addSeries(CandlestickSeries, { … })` call and the `series.priceScale().applyOptions(…)` line below it become `const series = this.addSeries(chart);`. Below `create()` add:

```ts
  /** The series for the current shape: candles, or the line. */
  private addSeries(chart: IChartApi): ISeriesApi<SeriesType> {
    const palette = chartPalette();
    const shared = { priceLineVisible: false, lastValueVisible: !this.viewport.isPhone(), priceFormat };
    const series: ISeriesApi<SeriesType> = this.line
      ? chart.addSeries(LineSeries, { ...lineSeriesColors(palette), ...shared })
      : chart.addSeries(CandlestickSeries, { ...candleSeriesColors(palette), ...shared });
    series.priceScale().applyOptions({ scaleMargins: CANDLE_SCALE_MARGINS });
    return series;
  }

  /** Swaps candles and line when `count` crosses the rule; true when it did. Called on a data load
   *  only, and never under the partner's hand: a load that lands mid-pan keeps the drawn shape
   *  until the next one. The seam and the baseline move to the new series. */
  private reshape(chart: IChartApi, count: number): boolean {
    const line = drawsAsLine(count);
    if (count === 0 || line === this.line || this.gesture) return false;
    this.line = line;
    const previous = this.series;
    const next = this.addSeries(chart);
    for (const primitive of [this.baseline, this.seam]) {
      if (!primitive) continue;
      previous?.detachPrimitive(primitive);
      next.attachPrimitive(primitive);
    }
    if (previous) chart.removeSeries(previous);
    this.series = next;
    return true;
  }
```

5. In `restyle()`, the last line becomes `series.applyOptions(this.line ? lineSeriesColors(palette) : candleSeriesColors(palette));`.

6. `render()` starts:

```ts
  private render(data: EquityCandlesResponse | null, points: CandlestickData<Time>[]): void {
    const chart = this.chart;
    if (!chart || !this.series) return;
    this.hoverIndex.set(null);
    let swapped = false;
    this.moveProgrammatically(() => {
      swapped = this.reshape(chart, points.length);
      this.draw(points);
    });
    chart.applyOptions({ timeScale: timeScaleOptions(data, this.line) });
```

   and its last lines, from `const view`, become:

```ts
    const view = data ? `${data.tf}/${data.basis}` : '';
    if (view && (swapped || view !== this.renderedView)) this.pendingView = view;
    // A swap refits the chart, so the preset it was showing has to land again.
    if (swapped && view === this.renderedView) this.appliedSeq = null;
    this.fitWhenVisible();
  }
```

   Below `render()` add:

```ts
  /** One point on a line is a marker: a line needs two. */
  private draw(points: CandlestickData<Time>[]): void {
    if (this.line) this.series?.applyOptions({ pointMarkersVisible: points.length === 1 });
    this.series?.setData(this.line ? toLineData(points) : points);
  }
```

`render` runs before the effect that applies a target, so clearing `appliedSeq` here moves the preset back in the same pass. The effect that hides the last-value tag on a phone calls `this.series?.applyOptions(…)` and needs no change.

- [ ] **Step 5: Run the tests and the gate**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include "src/app/workspaces/dashboard/panels/*.spec.ts" --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/ui/chart/chart-theme.spec.ts`
Expected: PASS, 0 failed.

Run: `grep -n "12" frontend/src/app/workspaces/dashboard/panels/equity-candles.model.ts`
Expected: the output names `EQUITY_LINE_BELOW = 12` (v278 gate A13).

- [ ] **Step 6: Look at it**

Dashboard at 390, 768 and 1440, both themes. On an interval with fewer than 12 candles (1W on a young account): one line across the plot, the hover readout with open, high, low and close, "Recording started" where it belongs. On an interval with more: candles. Drag and zoom either: the shape never changes under the hand.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/workspaces/dashboard/panels/equity-candles.model.ts frontend/src/app/workspaces/dashboard/panels/equity-candles.model.spec.ts frontend/src/app/workspaces/dashboard/panels/equity-candles.ts frontend/src/app/workspaces/dashboard/panels/equity-candles.spec.ts
git commit -m "feat(v277): an equity range with fewer than 12 candles draws as a line (V277-70b)"
```

# Phase 42: one chart toolbar, no second button style

### Task V277-71: `sb-chart-toolbar` composes `sb-button` and `sb-segmented`

**Model:** sonnet — a shared control rebuilt on two others across a desktop group and a phone menu, with one ARIA rule the shared button does not know.

§3.3 and correction 3: the toolbar keeps its name, its inputs and its outputs, and loses its own button style. The range is an `sb-segmented`; a layer toggle is a `secondary` `sb-button` with `pressed`; Layers is a `ghost` button; fullscreen is an `icon` button. In the phone menu a toggle is a `menuitemcheckbox`, which takes `aria-checked` and must not carry `aria-pressed`, so there the template sets the `pressed` class itself and leaves the `pressed` input alone.

**Files:**
- Modify: `frontend/src/app/ui/chart/chart-toolbar.ts`, `frontend/src/app/ui/chart/chart-toolbar.component.scss`, `frontend/src/app/ui/chart/chart-toolbar.spec.ts`
- Modify: `frontend/src/app/workspaces/watchlist/ticker-detail.spec.ts` (the one call-site spec that selects an old class)
- Unchanged (the ledger names them, and Step 4 runs them): `plan-chart.spec.ts` and `overview.spec.ts` drive the component or read `aria-label`; `gallery.spec.ts` selects nothing in it. `tests/.audit-keep.toml` is unchanged: its two toolbar keys name tests that keep their names.

**Interfaces:**
- Consumes: `Button` (`button[sb-button]`: `variant`, `pressed: boolean | null`, class `pressed`; V277-18), `Segmented` (`options: SegmentOption[]`, `label`, `value` model; `.segment`, outlined since V277-38), `ViewportService.isPhone`.
- Produces (V277-71b and v278 build on these): `sb-segmented.range` labelled "Range", first in `.bar`; `button[sb-button].layer-toggle` in `div.layers` from 640 and in `div.layers-menu > div.menu[role=menu]` below; `button[sb-button].layers-trigger[aria-haspopup=menu]`; `button[sb-button].fullscreen`, last. Inputs `chartKey`, `layers`, `ranges`, `range` and outputs `rangeChange`, `fullscreen` unchanged. No `.pill`, `.btn`, `.item`, `.toggle` or `.toggles`. The layout audit's selectors (`sb-chart-toolbar button.fullscreen`, `button[aria-haspopup=menu]`, `[role=menu]`) still match.

- [ ] **Step 1: Write the failing tests** in `chart-toolbar.spec.ts`

1. In `'toggles this chart\'s layers only, …'`: `texts('.toggle')` becomes `texts('.layers > .layer-toggle')`, and `querySelectorAll<HTMLButtonElement>('.toggle')[2]` becomes `querySelectorAll<HTMLButtonElement>('.layer-toggle')[2]`.
2. Replace `'marks the active range and emits the picked one'` with these four tests:

```ts
  it('marks the active range and emits the picked one', () => {
    const { fixture, el, texts } = mount('lg', FULL);
    expect(texts('.range .segment')).toEqual(['3M', '6M', '1Y', '2Y']);
    expect(el.querySelector('.range [role="group"]')!.getAttribute('aria-label')).toBe('Range');
    expect(texts('.range [aria-pressed="true"]')).toEqual(['6M']);
    const picked: string[] = [];
    fixture.componentInstance.rangeChange.subscribe((k) => picked.push(k));
    el.querySelectorAll<HTMLButtonElement>('.range .segment')[2].click();
    expect(picked).toEqual(['1Y']);
  });

  it('marks no range when the window matches none', () => {
    expect(mount('lg', { ...FULL, range: null }).texts('.range [aria-pressed="true"]')).toEqual([]);
  });

  it.each(['xs', 'lg'] as const)('is built from sb-button and sb-segmented only at %s (v277 §3.3)', (viewport) => {
    const { fixture, el } = mount(viewport, FULL);
    el.querySelector<HTMLButtonElement>('.layers-trigger')?.click();
    fixture.detectChanges();
    for (const button of el.querySelectorAll('button')) {
      expect(button.matches('[sb-button], .segment'), button.outerHTML).toBe(true);
    }
    expect(el.querySelector('.layer-toggle')!.classList).toContain('secondary');
    expect(el.querySelector('.fullscreen')!.classList).toContain('icon');
    if (viewport === 'xs') expect(el.querySelector('.layers-trigger')!.classList).toContain('ghost');
  });

  it('draws a shown layer pressed; a menu item says aria-checked and never aria-pressed', () => {
    const bar = mount('lg', FULL);
    const wide = bar.el.querySelector('.layer-toggle')!;
    expect([wide.classList.contains('pressed'), wide.getAttribute('aria-pressed')]).toEqual([true, 'true']);
    TestBed.resetTestingModule();
    const { fixture, el } = mount('xs', FULL);
    el.querySelector<HTMLButtonElement>('.layers-trigger')!.click();
    fixture.detectChanges();
    const item = el.querySelector<HTMLButtonElement>('[role="menuitemcheckbox"]')!;
    const state = () => [item.classList.contains('pressed'), item.getAttribute('aria-checked'), item.getAttribute('aria-pressed')];
    expect(state()).toEqual([true, 'true', null]);
    item.click();
    fixture.detectChanges();
    expect(state()).toEqual([false, 'false', null]);
  });
```

3. In `'collapses the toggles into a Layers menu below 640px; Escape closes it'`: `'.toggles'` becomes `'.layers'` and `texts('.pill')` becomes `texts('.range .segment')`.
4. `'keeps one row with 44px targets on a phone'` keeps its name and becomes:

```ts
  it('keeps one row with 44px targets on a phone', () => {
    const css = componentCss('app/ui/chart/chart-toolbar.ts');
    expect(css).toMatch(/\.bar\s*\{[^}]*flex-wrap:\s*nowrap/);
    // The heights are sb-button's and sb-segmented's --control-h (44px on touch); a rule here would be a second style.
    expect(css).not.toMatch(/min-height|font-size|border-color|cursor/);
    expect(css).toMatch(/\.fullscreen\s*\{[^}]*min-width:\s*var\(--control-h\)/);
    expect(css).not.toMatch(/\.(pill|btn|item|toggles?)\b/);
    // From 640px the toggles wrap and the range stays whole; on a phone the range shares the row.
    expect(css).toMatch(/^\.range\s*\{\s*flex:\s*none/m);
    expect(css).toMatch(/@media \(max-width: 639px\)\s*\{\s*\.range\s*\{\s*flex:\s*1 1 0/);
  });
```

`ticker-detail.spec.ts`: in `'puts the chart toolbar above the chart; a range pill sets the window (v255 §4)'` the name says "a range sets the window" and the selector becomes `'sb-chart-toolbar .range .segment'`.

- [ ] **Step 2: Run them to see them fail**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/chart/chart-toolbar.spec.ts --include src/app/workspaces/watchlist/ticker-detail.spec.ts`
Expected: FAIL — no `.range .segment` and no `.layer-toggle` in the toolbar; its stylesheet still sets `min-height`.

- [ ] **Step 3: Implement**

`chart-toolbar.ts`: import `Button` from `'../button'` and `SegmentOption, Segmented` from `'../segmented'`; add `imports: [Button, Segmented],` to the component. Below `labels` add:

```ts
  protected readonly rangeOptions = computed<SegmentOption[]>(() =>
    this.ranges().map(({ key, label }) => ({ value: key, label })));
```

The template becomes:

```ts
  template: `
    <div class="bar" role="toolbar" aria-label="Chart controls">
      @if (ranges().length) {
        <sb-segmented class="range" label="Range" [options]="rangeOptions()" [value]="range() ?? ''"
                      (valueChange)="rangeChange.emit($event)" />
      }
      @if (layers().length) {
        @if (phone()) {
          <div class="layers-menu">
            <button sb-button type="button" variant="ghost" class="layers-trigger" aria-haspopup="menu"
                    [attr.aria-expanded]="menuOpen()" (click)="menuOpen.set(!menuOpen())"
                    (keydown.escape)="menuOpen.set(false)">Layers</button>
            @if (menuOpen()) {
              <!-- eslint-disable-next-line @angular-eslint/template/interactive-supports-focus -->
              <div class="menu" role="menu" aria-label="Layers" (keydown.escape)="menuOpen.set(false)">
                @for (l of layers(); track l) {
                  <!-- A menu item says aria-checked, not aria-pressed, so only the pressed look is borrowed. -->
                  <button sb-button type="button" variant="secondary" class="layer-toggle" role="menuitemcheckbox"
                          [class.pressed]="on()[l]" [attr.aria-checked]="on()[l]" (click)="toggle(l)">{{ labels[l] }}</button>
                }
              </div>
            }
          </div>
        } @else {
          <div class="layers" role="group" aria-label="Overlays">
            @for (l of layers(); track l) {
              <button sb-button type="button" variant="secondary" class="layer-toggle" [pressed]="on()[l] ?? false"
                      (click)="toggle(l)">{{ labels[l] }}</button>
            }
          </div>
        }
      }
      <button sb-button type="button" variant="icon" class="fullscreen" aria-label="Fullscreen"
              (click)="fullscreen.emit()">⤢</button>
    </div>
  `,
```

The comment above `ChartRange` becomes:

```ts
/** v255 §4 -- one toolbar for every full-size chart: the range, overlay
 *  toggles remembered per chart (Handoff 7), fullscreen. Below 640 the
 *  toggles fold into a Layers menu so the bar stays one row. v277 §3.3: its
 *  controls are sb-segmented and sb-button; it has no button style of its own. */
```

and `DEFAULT_RANGE_KEY`'s comment ends "is the 6M range."

`chart-toolbar.component.scss` becomes:

```scss
@use 'sb' as *;

:host { display: block; min-width: 0; }

/* v277 §3.3: layout only. The look, the height and the 44px touch target of
   every control are sb-button's and sb-segmented's. flex-start keeps the
   range level with the first row when the layer toggles wrap. */
.bar {
  display: flex;
  flex-wrap: nowrap;
  align-items: flex-start;
  gap: var(--space-6);
  min-width: 0;
  padding: var(--space-4) 0;
}

/* Whole from 640px, where the layer toggles are what wraps; on a phone it
   takes the room Layers and Fullscreen leave. */
.range { flex: none; }

.layers { display: flex; flex-wrap: wrap; gap: var(--space-4); min-width: 0; }

.layers-menu { position: relative; flex: none; }

.menu {
  position: absolute;
  z-index: 3;
  top: calc(100% + var(--space-4));
  right: 0;
  display: grid;
  gap: var(--space-4);
  min-width: 160px;
  padding: var(--space-4);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--surface-raised);
}

/* Fullscreen has no range: the button is at the left edge. */
.layers-menu:first-child .menu { right: auto; left: 0; }

.menu .layer-toggle { justify-content: flex-start; }

.fullscreen { flex: none; min-width: var(--control-h); margin-left: auto; }

@include phone {
  .range { flex: 1 1 0; }
}
```

- [ ] **Step 4: Run the tests, the gates and the grep**

Run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/ui/chart/chart-toolbar.spec.ts --include src/app/workspaces/watchlist/ticker-detail.spec.ts --include src/app/workspaces/trades/why/plan-chart.spec.ts --include src/app/workspaces/analytics/tabs/overview.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts --include "src/app/ui/*.spec.ts"`
Expected: PASS, 0 failed.

Run: `git grep -nE "'[^']*\.(pill|btn|item|toggles?)\b" -- frontend/src/app/ui/chart/chart-toolbar.spec.ts frontend/src/app/workspaces/watchlist/ticker-detail.spec.ts; git grep -ln "sb-chart-toolbar" -- frontend/src/app/workspaces/trades/why/plan-chart.ts frontend/src/app/workspaces/watchlist/ticker-detail.ts`
Expected: nothing from the first; both files from the second (v278 gate A12).

- [ ] **Step 5: Look at it**

The gallery (`/ui`) and a ticker page, both themes. The layout was measured while planning, with the compiled styles:
- 390: one row; four 60x44 ranges, Layers, Fullscreen 44x44. The open menu is 160px wide, inside the screen, its items left-aligned at 44px.
- 768 and 1023: 44px controls. Six layer toggles take one row or wrap to two, by the panel's width; the range and Fullscreen stay level with the first row and never shrink.
- 1024 and up: one 32px row.
- At 320 the range scrolls 4px inside its own track; the page does not scroll sideways.

With the keyboard: arrows move inside the range, Escape closes the menu, and a shown layer reads as pressed (as checked in the menu).

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/chart/chart-toolbar.ts frontend/src/app/ui/chart/chart-toolbar.component.scss frontend/src/app/ui/chart/chart-toolbar.spec.ts frontend/src/app/workspaces/watchlist/ticker-detail.spec.ts
git commit -m "feat(v277): the chart toolbar is built from the shared button and segmented control (V277-71)"
```
