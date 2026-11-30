# v257 — Analytics overview charts, part 1: canvas draw-in

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v255-chart-visualizations-design.md](../specs/2026-11-26-v255-chart-visualizations-design.md) (§4 Draw-in, Tests: Reduced motion)
**Index:** [2026-11-29-v257-analytics-overview-charts_0-index.md](2026-11-29-v257-analytics-overview-charts_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff (2, 10) apply.

Decision: the canvas draw-in runs only where no `sb-chart-container` already reveals the chart. `ChartContainer`'s surface carries v168's inset draw-in for every framed chart; `TradeChart` gives its `.plot` the `'canvas'` shape only when it is not inside one (the fullscreen chart), and `sb-time-series` (never framed: the overview's equity and drawdown) always.

### Task V257-0: Canvas draw-in on first load

**Model:** sonnet — one more shape on an existing directive plus two host bindings; the replay and double-reveal traps are decided below.

**Files:**
- Modify: `frontend/src/app/ui/motion/draw-in.ts`
- Modify: `frontend/src/app/ui/motion/draw-in.spec.ts`
- Modify (created by V252-4): `frontend/src/styles/_motion.scss`
- Modify: `frontend/src/app/ui/motion-css.spec.ts`
- Modify: `frontend/src/app/ui/chart/trade-chart.ts`
- Modify: `frontend/src/app/ui/chart/trade-chart.spec.ts`
- Modify: `frontend/src/app/ui/chart/time-series.ts`
- Modify: `frontend/src/app/ui/chart/time-series.spec.ts`

**Interfaces:**
- Consumes: `DrawIn` (`[sbDrawIn]`, `drawShape`, `drawReady`) after V253-4 (`MotionService.animate()`); `RouteEntryService.claim(key)` (root; once per route activation); V253-4 `provideMotion(boolean)`; V253-5's one reduced-motion block; `ChartContainer` (its `.surface` already carries the inset draw-in); V255-9b template `.plot`.
- Produces (V257-1's overview charts inherit it): `DrawShape` gains `'canvas'` (class `sb-draw-in-canvas`, keyframe `sb-canvas-reveal`); `export const DRAW_IN_CANVAS_MS = 600`; `sb-time-series` reveals its plot once per activation under key `time-series:<label up to its first comma>`; `TradeChart` reveals `.plot` under `trade-chart:<chartKey>:<ticker>` when no `sb-chart-container` frames it.

Rules (spec §4, Handoff 13):

- **Never two reveals.** `ChartContainer` reveals every framed chart already (v168). `TradeChart` finds it with `inject(ChartContainer, { optional: true })`; projection keeps the declaration-time injector, so a chart written inside `<sb-chart-container>` finds it and the fullscreen copy, written beside it, does not.
- **Never on refresh.** The directive spends one claim per instance and one per key and route activation, so a refetch, a re-created host and a second opening of the fullscreen all show at once. Keys are therefore stable: `sb-time-series` drops everything after the label's first comma, because the rest changes with the data (unit today, `N=782, max drawdown …` in v257).
- **Only with data.** `drawReady` waits for the first bar or point; an empty chart spends nothing.
- **Reduced motion:** no class (`animate()` false), and `animation: none` in the one block.

- [ ] **Step 1: Check that plan v255 (and v253 with it) is merged**

Run, one at a time:

```bash
git grep -n -E "sb-chart-fullscreen|class ChartToolbar|class LivePill|class=.plot" -- frontend/src/app/ui/chart
git grep -n -E "def (r_histogram_body|daily_r_body)" -- swingbot/core/analytics/page_bodies.py
git grep -n -E "R_BASIS_LABEL|EMPTY_SCOPE_TEXT" -- frontend/src/app/ui/chart/aggregate-caption.ts
git grep -n "provideMotion" -- frontend/src/app/ui/motion/motion.service.ts
```

Expected: every symbol is found. A missing one stops the plan: report `BLOCKED: <symbol>` and change nothing.

- [ ] **Step 2: Write the failing directive and CSS tests**

In `frontend/src/app/ui/motion/draw-in.spec.ts`, add `DRAW_IN_CANVAS_MS` to the `./draw-in` import and append inside `describe('DrawIn (spec v168 §3 #9)', …)`:

```ts
  it('uses the canvas reveal for drawShape canvas (v255 §4)', () => {
    configure(true);
    const { chart, starts } = mount((host) => host.shape.set('canvas'));
    expect(chart().classList).toContain('sb-draw-in-canvas');
    expect(chart().classList).not.toContain('sb-draw-in');
    expect(starts.count('draw-in')).toBe(1);
  });

  it('spends the canvas claim but never clips with motion off', () => {
    configure(false);
    const { chart, entry } = mount((host) => host.shape.set('canvas'));
    expect(chart().classList).not.toContain('sb-draw-in-canvas');
    expect(entry.claim('sparkline:Equity')).toBe(false);
  });

  it('does not replay the canvas reveal when the chart is re-created', () => {
    configure(true);
    const { fixture, chart, starts } = mount((host) => host.shape.set('canvas'));
    fixture.componentInstance.shown.set(false);
    fixture.detectChanges();
    fixture.componentInstance.shown.set(true);
    fixture.detectChanges();
    expect(chart().classList).not.toContain('sb-draw-in-canvas');
    expect(starts.count('draw-in')).toBe(1);
  });

  it('takes the canvas class off on its own, shorter fallback', async () => {
    configure(true);
    const { chart } = mount((host) => host.shape.set('canvas'));
    expect(DRAW_IN_CANVAS_MS).toBeLessThan(DRAW_FALLBACK_MS);
    await new Promise((resolve) => setTimeout(resolve, DRAW_IN_CANVAS_MS + 250));
    expect(chart().classList).not.toContain('sb-draw-in-canvas');
  });
```

In `frontend/src/app/ui/motion-css.spec.ts`:

1. Append `'sb-canvas-reveal',` to `KEYFRAMES` (last entry, under a `// new (v255 §4)` comment).
2. Add `'.sb-draw-in-canvas'` to `ENTRANCES` and to the `TRANSIENT` set.
3. In V253-5's `draws no chart in and stills the skeleton bars`, add `':root .sb-draw-in-canvas'` to the list of selectors.
4. Add `import { DRAW_IN_CANVAS_MS } from './motion/draw-in';` and, inside `describe('the motion classes (v168 §3)', …)`:

```ts
  it('reveals a canvas left to right in the time the directive waits for (v255 §4)', () => {
    const body = Object.fromEntries(keyframeList(MOTION));
    expect(body['sb-canvas-reveal']).toBe('from { clip-path: inset(0 100% 0 0); } to { clip-path: inset(0); }');
    expect(bodiesFor(MOTION, '.sb-draw-in-canvas')[0])
      .toContain(`animation: sb-canvas-reveal ${DRAW_IN_CANVAS_MS}ms var(--ease-out) backwards;`);
  });
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/motion/draw-in.spec.ts --include src/app/ui/motion-css.spec.ts`
Expected: FAIL — `DRAW_IN_CANVAS_MS` is not exported; no `sb-canvas-reveal`.

- [ ] **Step 3: Implement the shape**

In `frontend/src/app/ui/motion/draw-in.ts`, `DrawShape` becomes `'inset' | 'circle' | 'canvas'`; below `DRAW_FALLBACK_MS` add:

```ts
/** v255 §4: the canvas reveal's length; `_motion.scss` writes the same number (motion-css.spec.ts). */
export const DRAW_IN_CANVAS_MS = 600;
```

replace `CLASS_FOR` with:

```ts
const CLASS_FOR: Record<DrawShape, string> = {
  inset: 'sb-draw-in', circle: 'sb-draw-in-radial', canvas: 'sb-draw-in-canvas',
};

const FALLBACK_FOR: Record<DrawShape, number> = {
  inset: DRAW_FALLBACK_MS, circle: DRAW_FALLBACK_MS, canvas: DRAW_IN_CANVAS_MS + 200,
};
```

in `begin`, `this.start(CLASS_FOR[this.drawShape()], key);` becomes `this.start(this.drawShape(), key);`, and `start` becomes:

```ts
  private start(shape: DrawShape, key: string): void {
    this.playing = CLASS_FOR[shape];
    this.host.classList.add(this.playing);
    this.host.addEventListener('animationend', this.onEnd);
    this.starts.record('draw-in', key);
    this.timer = setTimeout(() => this.finish(), FALLBACK_FOR[shape]);
  }
```

In `frontend/src/styles/_motion.scss`: below `@keyframes sb-draw-circle` add

```css
@keyframes sb-canvas-reveal { from { clip-path: inset(0 100% 0 0); } to { clip-path: inset(0); } }  /* v255 §4: ui/motion/draw-in.ts */
```

below `.sb-draw-in-radial { … }` add

```css
/* v255 §4: a lightweight-charts plot; as long as DRAW_IN_CANVAS_MS. */
.sb-draw-in-canvas {
  animation: sb-canvas-reveal 600ms var(--ease-out) backwards;
  will-change: clip-path;
}
```

and in the one reduced-motion block, `:root .sb-draw-in-radial { animation: none; }` becomes

```css
  :root .sb-draw-in-radial,
  :root .sb-draw-in-canvas { animation: none; }
```

Run the Step 2 command. Expected: PASS, 0 failed.

- [ ] **Step 4: Write the failing chart tests**

In `frontend/src/app/ui/chart/trade-chart.spec.ts`, add `Component` to the `@angular/core` import, `import { ChartContainer } from '../chart-container';`, `import { provideMotion } from '../motion/motion.service';`, and append:

```ts
@Component({
  imports: [ChartContainer, TradeChart],
  template: `<sb-chart-container caption="AAPL"><sb-trade-chart [data]="data" /></sb-chart-container>`,
})
class FramedHost { readonly data = PAYLOAD; }

describe('TradeChart canvas draw-in (v255 §4)', () => {
  function configure(animate: boolean) {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(), provideMotion(animate),
        { provide: THEME_STORAGE, useValue: { get: () => 'graphite', set: () => {} } },
      ],
    });
  }
  function unframed(data: unknown = PAYLOAD) {
    const fixture = TestBed.createComponent(TradeChart);
    fixture.componentRef.setInput('chartKey', 'fullscreen');
    fixture.componentRef.setInput('data', data);
    fixture.detectChanges();
    const plot = () => (fixture.nativeElement as HTMLElement).querySelector('.plot')!;
    return { fixture, plot };
  }

  it('reveals an unframed chart (the fullscreen copy) once', () => {
    configure(true);
    expect(unframed().plot().classList).toContain('sb-draw-in-canvas');
    expect(unframed().plot().classList).not.toContain('sb-draw-in-canvas');
  });

  it('waits for bars, and a refetch never replays it', () => {
    configure(true);
    const { fixture, plot } = unframed(null);
    expect(plot().classList).not.toContain('sb-draw-in-canvas');
    fixture.componentRef.setInput('data', { ...(PAYLOAD as object), ohlcv: [] });
    fixture.detectChanges();
    expect(plot().classList).not.toContain('sb-draw-in-canvas');
    fixture.componentRef.setInput('data', PAYLOAD);
    fixture.detectChanges();
    expect(plot().classList).toContain('sb-draw-in-canvas');
    plot().dispatchEvent(new Event('animationend'));
    fixture.componentRef.setInput('data', { ...(PAYLOAD as object) });
    fixture.detectChanges();
    expect(plot().classList).not.toContain('sb-draw-in-canvas');
  });

  it('leaves a framed chart to its container: one reveal, not two', () => {
    configure(true);
    const fixture = TestBed.createComponent(FramedHost);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('.surface')!.classList).toContain('sb-draw-in');
    expect(el.querySelector('.plot')!.classList).not.toContain('sb-draw-in-canvas');
  });

  it('shows at once under reduced motion', () => {
    configure(false);
    expect(unframed().plot().classList).not.toContain('sb-draw-in-canvas');
  });
});
```

In `frontend/src/app/ui/chart/time-series.spec.ts`, add `import { MotionStarts } from '../motion/motion-starts';`, `import { provideMotion } from '../motion/motion.service';`, and append:

```ts
describe('sb-time-series draw-in (v255 §4)', () => {
  function create(animate: boolean, points: readonly TimeSeriesDatum[], label = 'Equity curve') {
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), provideMotion(animate),
        { provide: THEME_STORAGE, useValue: { get: () => 'graphite', set: () => {} } }],
    });
    return add(points, label);
  }
  function add(points: readonly TimeSeriesDatum[], label: string) {
    const fixture = TestBed.createComponent(TimeSeries);
    fixture.componentRef.setInput('kind', 'area');
    fixture.componentRef.setInput('points', points);
    fixture.componentRef.setInput('label', label);
    fixture.detectChanges();
    return fixture;
  }
  const drawing = (fixture: ComponentFixture<TimeSeries>) =>
    (fixture.nativeElement as HTMLElement).querySelector('.plot')!.classList.contains('sb-draw-in-canvas');

  it('reveals the plot on first load under a stable key', () => {
    expect(drawing(create(true, EQUITY, 'Equity curve, N=782'))).toBe(true);
    expect(TestBed.inject(MotionStarts).entries()).toContainEqual({ kind: 'draw-in', key: 'time-series:Equity curve' });
  });

  it('never replays: new points, a new unit in the label, a re-created chart', () => {
    const fixture = create(true, EQUITY, 'Equity curve, cumulative R per closed trade');
    (fixture.nativeElement as HTMLElement).querySelector('.plot')!.dispatchEvent(new Event('animationend'));
    set(fixture, 'points', EQUITY.slice(0, 2));
    set(fixture, 'label', 'Equity curve, cumulative $ per closed trade');
    expect(drawing(fixture)).toBe(false);
    fixture.destroy();
    expect(drawing(add(EQUITY, 'Equity curve, cumulative $ per closed trade'))).toBe(false);
  });

  it('gives two different charts their own reveal', () => {
    expect(drawing(create(true, EQUITY))).toBe(true);
    expect(drawing(add(EQUITY, 'Drawdown'))).toBe(true);
  });

  it('waits for points', () => {
    const fixture = create(true, []);
    expect(drawing(fixture)).toBe(false);
    set(fixture, 'points', EQUITY);
    expect(drawing(fixture)).toBe(true);
  });

  it('shows at once under reduced motion', () => {
    expect(drawing(create(false, EQUITY))).toBe(false);
  });
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/trade-chart.spec.ts --include src/app/ui/chart/time-series.spec.ts`
Expected: FAIL — neither plot carries `sb-draw-in-canvas`.

- [ ] **Step 5: Bind it in the two charts**

In `frontend/src/app/ui/chart/trade-chart.ts`: import `ChartContainer` from `'../chart-container'` and `DrawIn` from `'../motion/draw-in'`; add `DrawIn` to the component's `imports`; in the template, `<div class="plot">` becomes

```html
    <div class="plot" [sbDrawIn]="drawKey()" drawShape="canvas" [drawReady]="drawReady()">
```

and below `chartKey` in the class add:

```ts
  /** v255 §4: a framed chart is revealed by its container; only an unframed
   *  one (the fullscreen copy) draws in here. */
  private readonly framed = inject(ChartContainer, { optional: true }) !== null;
  protected readonly drawKey = computed(() => `trade-chart:${this.chartKey()}:${this.data()?.ticker ?? ''}`);
  protected readonly drawReady = computed(() => !this.framed && (this.data()?.ohlcv.length ?? 0) > 0);
```

In `frontend/src/app/ui/chart/time-series.ts`: add `computed` to the `@angular/core` import, `import { DrawIn } from '../motion/draw-in';`, `imports: [DrawIn],` to the component, replace the template with

```ts
  template: `<div class="plot" #plot [sbDrawIn]="drawKey()" drawShape="canvas" [drawReady]="points().length > 0"></div>`,
```

and below `label` add:

```ts
  /** v255 §4: once per chart. The label's tail changes with the data (unit,
   *  N, drawdown), so only its head keys the reveal: a refetch never replays it. */
  protected readonly drawKey = computed(() => `time-series:${this.label().split(',')[0]}`);
```

- [ ] **Step 6: Run the task's specs**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/motion/draw-in.spec.ts --include src/app/ui/motion-css.spec.ts --include src/app/ui/motion-home.spec.ts --include src/app/ui/chart/trade-chart.spec.ts --include src/app/ui/chart/time-series.spec.ts --include src/app/ui/chart-container.spec.ts --include src/app/workspaces/analytics/tabs/overview.spec.ts --include src/app/workspaces/trades/why/plan-chart.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/ui/motion/draw-in.ts frontend/src/app/ui/motion/draw-in.spec.ts \
  frontend/src/styles/_motion.scss frontend/src/app/ui/motion-css.spec.ts
git commit -m "feat(ui): canvas draw-in shape, stilled under reduced motion (V257-0)"
git add frontend/src/app/ui/chart/trade-chart.ts frontend/src/app/ui/chart/trade-chart.spec.ts \
  frontend/src/app/ui/chart/time-series.ts frontend/src/app/ui/chart/time-series.spec.ts
git commit -m "feat(ui): time series and the fullscreen chart draw in once on first load (V257-0)"
```
