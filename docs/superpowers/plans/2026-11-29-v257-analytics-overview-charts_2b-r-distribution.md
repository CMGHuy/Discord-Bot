# v257 — Analytics overview charts, part 2b: R distribution

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v255-chart-visualizations-design.md](../specs/2026-11-26-v255-chart-visualizations-design.md) (§2.2, §2.4)
**Index:** [2026-11-29-v257-analytics-overview-charts_0-index.md](2026-11-29-v257-analytics-overview-charts_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff (3, 4, 6, 7, 9) apply to every task here.

Tasks, in file order: V257-2, V257-2b, after V257-1d. Part 2's header states the rules shared by every panel: error, then loading, then empty, then the chart; the ledger is named from the payload. V257-1b's `emptyScopeText`, `Async` import, `.thin` and `.weak-note` are in `overview.ts` and its stylesheet.

### Task V257-2: R distribution figures; histogram markers and counts

**Model:** sonnet — one pure module and two optional inputs on an existing chart; labels, positions and copy are fixed below.

Split from the ledger row at 20 KB: V257-2b puts them on the overview.

**Files:**
- Create: `frontend/src/app/workspaces/analytics/tabs/r-distribution.ts`
- Create: `frontend/src/app/workspaces/analytics/tabs/r-distribution.spec.ts`
- Modify: `frontend/src/app/ui/histogram.ts`
- Modify: `frontend/src/app/ui/histogram.spec.ts`
- Modify (created by V252): `frontend/src/app/ui/histogram.component.scss`

**Interfaces:**
- Consumes: V255-4 `AnalyticsRHistogram`, `RHistogramBin`, `nCaption`, `isSmallN`, `ledgerLabel`, `signedR`, `R_BASIS_LABEL`, `WEAK_LEDGER_NOTE`; V252-8's `histogram.component.scss` and its `host` bindings (`--chart-stroke-thin`, `--chart-bar-gap`).
- Produces: `binLabel(b: RHistogramBin): string`; `rPosition(r: number, bins: readonly RHistogramBin[]): number`; `rDistribution(h: AnalyticsRHistogram | null, ledger: LedgerScope): RDistribution | null`; `interface RDistribution {bins: HistogramBin[]; markers: HistogramMarker[]; caption: string; exTop: string | null; smallN: boolean; summary: string}`; `isLossBin(bin: HistogramBin): boolean`; `Histogram.markers = input<readonly HistogramMarker[]>([])`; `Histogram.showCounts = input(false)`; `interface HistogramMarker {position: number; label: string; muted: boolean}`.

Rules (spec §2.2, §2.4; Handoff 3, 6):

- `position` is in bin units, 0 at the start of the first bar. `sb-histogram` lists its bars downward, so the start is the top edge and a marker is a horizontal line across the bars.
- A mean or median inside an open bin has no scale there: its marker sits at that bin's middle.
- `showCounts` prints `n=12` at every bar, the open outer bins included, and widens the label column for `+3.5 to +4R`. Every other histogram in the app sets neither input and renders as before.
- Below 30 trades the markers are muted and the caption says so; the bars still draw. Trades whose R could not be computed are named, because they are in the equity header's N and not in this one.

- [ ] **Step 1: Write the failing module test**

Create `frontend/src/app/workspaces/analytics/tabs/r-distribution.spec.ts`:

```ts
import { describe, expect, it } from 'vitest';

import { AnalyticsRHistogram, RHistogramBin } from '../../../api/models';
import { binLabel, isLossBin, rDistribution, rPosition } from './r-distribution';

/** The server's 14 bins (V255-3): open, twelve of 0.5R from −2, open. */
const BINS: RHistogramBin[] = [
  { lo: null, hi: -2, n: 3 },
  ...Array.from({ length: 12 }, (_, i) => ({ lo: -2 + i * 0.5, hi: -1.5 + i * 0.5, n: i })),
  { lo: 4, hi: null, n: 5 },
];
const body = (over: Partial<AnalyticsRHistogram> = {}): AnalyticsRHistogram => ({
  bins: BINS, mean_r: 0.21, median_r: -0.1, mean_r_ex_top: 0.17, skipped_n: 0, as_of: '2026-11-20',
  scope: { from: null, to: null, ledger: 'main', strategy: null, horizon: null, direction: null }, n: 782, ...over,
});

describe('binLabel (v255 §2.2)', () => {
  it('signs every edge with a true minus and leaves zero bare', () => {
    expect(BINS.map(binLabel)).toEqual([
      '< −2R', '−2 to −1.5R', '−1.5 to −1R', '−1 to −0.5R', '−0.5 to 0R', '0 to +0.5R', '+0.5 to +1R',
      '+1 to +1.5R', '+1.5 to +2R', '+2 to +2.5R', '+2.5 to +3R', '+3 to +3.5R', '+3.5 to +4R', '≥ +4R',
    ]);
    expect(BINS.map(binLabel).join('')).not.toContain('-');
  });

  it('marks exactly the bins below zero as losses, the open one included', () => {
    const losses = BINS.map((b) => isLossBin({ label: binLabel(b), count: b.n }));
    expect(losses).toEqual([...Array(5).fill(true), ...Array(9).fill(false)]);
  });
});

describe('rPosition', () => {
  it('maps R to bin units', () => {
    expect([-2, -1.75, 0, 0.25, 3.75].map((r) => rPosition(r, BINS))).toEqual([1, 1.5, 5, 5.5, 12.5]);
  });

  it('sits mid-bin in an open bin, and stays in range at every edge', () => {
    expect([-9, -2.0001, 4, 30].map((r) => rPosition(r, BINS))).toEqual([0.5, 0.5, 13.5, 13.5]);
  });
});

describe('rDistribution (v255 §2.2, §2.4)', () => {
  it('reads bins, both markers, the caption with N, ledger and basis, and the mean without the top trade', () => {
    const d = rDistribution(body(), 'main')!;
    expect(d.bins).toHaveLength(14);
    expect(d.bins[0]).toEqual({ label: '< −2R', count: 3 });
    expect(d.bins[13]).toEqual({ label: '≥ +4R', count: 5 });
    expect(d.markers.map((m) => [m.label, m.muted])).toEqual([['mean +0.21R', false], ['median −0.10R', false]]);
    expect(d.markers[0].position).toBeCloseTo(5.42, 6);
    expect(d.caption).toBe(
      'mean +0.21R · median −0.10R · N=782 · main ledger · realised, before tax; gross of fees');
    expect(d.exTop).toBe('+0.17R without the top trade');
    expect([d.smallN, d.summary]).toEqual([false, 'R distribution, N=782, mean +0.21R, median −0.10R']);
  });

  it('mutes the markers below 30 and keeps the bins; 30 is enough', () => {
    const thin = rDistribution(body({ n: 29 }), 'main')!;
    expect([thin.smallN, thin.markers.every((m) => m.muted), thin.bins.length]).toEqual([true, true, 14]);
    expect(thin.caption).toContain('N=29, too few trades to judge');
    expect(rDistribution(body({ n: 30 }), 'main')!.smallN).toBe(false);
  });

  it('flags the weak ledger', () => {
    expect(rDistribution(body(), 'both')!.caption)
      .toContain('main + weak ledgers · realised, before tax; gross of fees · includes weak-ledger trades (unvalidated)');
    expect(rDistribution(body(), 'main')!.caption).not.toContain('unvalidated');
  });

  it('names the trades left out for want of an R', () => {
    expect(rDistribution(body({ skipped_n: 3 }), 'main')!.caption).toContain(' · 3 without a computable R left out');
    expect(rDistribution(body(), 'main')!.caption).not.toContain('left out');
  });

  it('drops what the server could not compute', () => {
    const one = rDistribution(body({ n: 1, mean_r_ex_top: null }), 'main')!;
    expect(one.exTop).toBeNull();
    expect(rDistribution(body({ mean_r: null, median_r: null }), 'main')!.markers).toEqual([]);
  });

  it('is null for no payload, for an empty scope and for no bins', () => {
    expect(rDistribution(null, 'main')).toBeNull();
    expect(rDistribution(body({ n: 0, bins: [], mean_r: null, median_r: null }), 'main')).toBeNull();
    expect(rDistribution(body({ bins: [] }), 'main')).toBeNull();
  });
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/tabs/r-distribution.spec.ts`
Expected: FAIL — `./r-distribution` does not exist.

- [ ] **Step 2: Write the failing histogram tests**

In `frontend/src/app/ui/histogram.spec.ts`, add `HistogramMarker` to the `./histogram` import and append:

```ts
describe('Histogram markers and counts (v255 §2.2)', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });
  const BINS: HistogramBin[] = ['a', 'b', 'c', 'd'].map((label, i) => ({ label, count: i }));
  const MARKERS: HistogramMarker[] = [
    { position: 1, label: 'mean +0.21R', muted: false }, { position: 3, label: 'median −0.10R', muted: true },
  ];
  function mount(inputs: Record<string, unknown>) {
    const fixture = TestBed.createComponent(Histogram);
    fixture.componentRef.setInput('bins', BINS);
    for (const [name, value] of Object.entries(inputs)) fixture.componentRef.setInput(name, value);
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }
  const tops = (el: HTMLElement) => [...el.querySelectorAll<HTMLElement>('.marker')].map((m) => m.style.top);

  it('draws each marker as a labelled line at its place in bin units', () => {
    const el = mount({ markers: MARKERS });
    expect(tops(el)).toEqual(['25%', '75%']);
    expect([...el.querySelectorAll('.marker-label')].map((l) => l.textContent)).toEqual(['mean +0.21R', 'median −0.10R']);
    expect([...el.querySelectorAll('.marker')].map((m) => m.classList.contains('muted'))).toEqual([false, true]);
    expect(el.querySelector('.markers')!.getAttribute('aria-hidden')).toBe('true');
  });

  it('keeps a marker inside the bars, and draws none without bins', () => {
    expect(tops(mount({ markers: [{ position: -1, label: 'x', muted: false }, { position: 9, label: 'y', muted: false }] })))
      .toEqual(['0%', '100%']);
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    expect(mount({ bins: [], markers: MARKERS }).querySelector('.marker')).toBeNull();
  });

  it('prints n= beside every bar when counts are on', () => {
    const el = mount({ showCounts: true });
    expect([...el.querySelectorAll('.count')].map((c) => c.textContent!.trim())).toEqual(['n=0', 'n=1', 'n=2', 'n=3']);
    expect(el.classList).toContain('counted');
  });

  it('leaves every other histogram as it was', () => {
    const el = mount({});
    expect([...el.querySelectorAll('.count')].map((c) => c.textContent!.trim())).toEqual(['0', '1', '2', '3']);
    expect([el.classList.contains('counted'), el.querySelector('.markers')]).toEqual([false, null]);
  });

  it('never takes a pointer, and gives the long labels a wider column', () => {
    const css = componentCss('app/ui/histogram.ts');
    expect(ruleBody(css, '.markers')).toContain('pointer-events: none;');
    expect(css).toMatch(/:host\(\.counted\) \.wrap,\s*:host\(\.counted\) li\s*\{\s*grid-template-columns: 6\.5rem 1fr 3\.5rem;/);
  });
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/histogram.spec.ts`
Expected: FAIL — `markers` is not an input.

- [ ] **Step 3: Implement the module**

Create `frontend/src/app/workspaces/analytics/tabs/r-distribution.ts`:

```ts
import { AnalyticsRHistogram, LedgerScope, RHistogramBin } from '../../../api/models';
import {
  R_BASIS_LABEL, WEAK_LEDGER_NOTE, isSmallN, ledgerLabel, nCaption, signedR,
} from '../../../ui/chart/aggregate-caption';
import { HistogramBin, HistogramMarker } from '../../../ui/histogram';

/** v255 §2.2 -- the server's R histogram, worded and placed for `sb-histogram`. */
export interface RDistribution {
  bins: HistogramBin[];
  markers: HistogramMarker[];
  caption: string;
  exTop: string | null;
  smallN: boolean;
  summary: string;
}

/** `−1.5`, `0`, `+2`: an edge keeps only the decimals it has. */
function edge(value: number): string {
  if (value === 0) return '0';
  return `${value < 0 ? '−' : '+'}${Math.abs(value)}`;
}

export function binLabel(b: RHistogramBin): string {
  if (b.lo === null) return `< ${edge(b.hi ?? 0)}R`;
  if (b.hi === null) return `≥ ${edge(b.lo)}R`;
  return `${edge(b.lo)} to ${edge(b.hi)}R`;
}

/** Every bin left of zero starts with a minus, the open one after its `<`. */
export function isLossBin(bin: HistogramBin): boolean {
  return /^(?:< )?−/.test(bin.label);
}

const holds = (b: RHistogramBin, r: number): boolean =>
  (b.lo === null || r >= b.lo) && (b.hi === null || r < b.hi);

/** Where `r` falls in bin units; mid-bin in an open bin, which has no scale. */
export function rPosition(r: number, bins: readonly RHistogramBin[]): number {
  const index = Math.max(0, bins.findIndex((b) => holds(b, r)));
  const { lo, hi } = bins[index];
  return lo === null || hi === null ? index + 0.5 : index + (r - lo) / (hi - lo);
}

function marker(name: string, r: number | null, h: AnalyticsRHistogram, muted: boolean): HistogramMarker[] {
  if (r === null) return [];
  return [{ position: rPosition(r, h.bins), label: `${name} ${signedR(r)}`, muted }];
}

/** Null when there is nothing to draw: no payload, or an empty scope. */
export function rDistribution(h: AnalyticsRHistogram | null, ledger: LedgerScope): RDistribution | null {
  if (!h || h.n === 0 || !h.bins.length) return null;
  const smallN = isSmallN(h.n);
  const mean = `mean ${signedR(h.mean_r)}`;
  const median = `median ${signedR(h.median_r)}`;
  return {
    bins: h.bins.map((b) => ({ label: binLabel(b), count: b.n })),
    markers: [...marker('mean', h.mean_r, h, smallN), ...marker('median', h.median_r, h, smallN)],
    caption: [
      mean, median, nCaption(h.n), ledgerLabel(ledger), R_BASIS_LABEL,
      ...(ledger === 'main' ? [] : [WEAK_LEDGER_NOTE]),
      ...(h.skipped_n > 0 ? [`${h.skipped_n} without a computable R left out`] : []),
    ].join(' · '),
    exTop: h.mean_r_ex_top === null ? null : `${signedR(h.mean_r_ex_top)} without the top trade`,
    smallN,
    summary: `R distribution, N=${h.n.toLocaleString('en-US')}, ${mean}, ${median}`,
  };
}
```

- [ ] **Step 4: Implement the histogram inputs**

In `frontend/src/app/ui/histogram.ts`:

1. Below `HistogramBin`:

```ts
/** v255 §2.2: a labelled line across the bars. `position` is in bin units, 0
 *  at the top edge of the first bar; `muted` greys it (too few to judge). */
export interface HistogramMarker {
  position: number;
  label: string;
  muted: boolean;
}
```

2. `host` gains `'[class.counted]': 'showCounts()'`.
3. The count span becomes `<span class="count num">{{ showCounts() ? 'n=' + bin.count : bin.count }}</span>`, and after `</ul>`:

```html
      @if (placed().length) {
        <div class="markers" aria-hidden="true">
          @for (m of placed(); track m.label) {
            <div class="marker" [class.muted]="m.muted" [style.top.%]="m.top"><span class="marker-label num">{{ m.label }}</span></div>
          }
        </div>
      }
```

(Hidden from assistive technology: the caption beside the chart states both figures.)

4. In the class, below `referenceLine`:

```ts
  /** v255 §2.2: the mean and median lines. */
  readonly markers = input<readonly HistogramMarker[]>([]);
  /** v255 §2.2: prints `n=12` at every bar and widens the label column. */
  readonly showCounts = input(false);

  protected readonly placed = computed(() => {
    const bins = this.bins().length;
    if (!bins) return [];
    return this.markers().map((m) => ({ ...m, top: Math.min(100, Math.max(0, (m.position / bins) * 100)) }));
  });
```

In `frontend/src/app/ui/histogram.component.scss`, append:

```scss
/* v255 §2.2: long signed range labels and "n=" counts. */
:host(.counted) .wrap,
:host(.counted) li { grid-template-columns: 6.5rem 1fr 3.5rem; }

/* The marker layer lies on the list itself, over the bar column. */
:host(.counted) .wrap > ul { grid-row: 1; }
.markers {
  grid-column: 2;
  grid-row: 1;
  position: relative;
  pointer-events: none;
}
.marker {
  position: absolute;
  right: 0;
  left: 0;
  border-top: calc(var(--chart-stroke-thin) * 1px) dashed var(--text);
  color: var(--text);
}
.marker.muted { border-color: var(--text-muted); color: var(--text-muted); }
.marker-label {
  position: absolute;
  right: 0;
  padding: 0 var(--space-4);
  background: var(--surface);
  font-size: var(--text-micro);
  line-height: 1.2;
  white-space: nowrap;
  transform: translateY(-50%);
}
/* Mean and median often fall on one bar: the second label takes the other side. */
.marker:nth-child(even) .marker-label { right: auto; left: 0; }
```

- [ ] **Step 5: Run the task's specs**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/tabs/r-distribution.spec.ts --include src/app/ui/histogram.spec.ts --include src/app/ui/hit-area.spec.ts --include src/app/workspaces/analytics/tabs/execution.spec.ts --include src/app/workspaces/analytics/tabs/edge.spec.ts --include src/app/workspaces/analytics/tabs/pipeline.spec.ts --include src/app/workspaces/analytics/tabs/partials.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/radius.spec.ts --include src/app/ui/spacing.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/histogram.ts frontend/src/app/ui/histogram.component.scss frontend/src/app/ui/histogram.spec.ts
git commit -m "feat(ui): sb-histogram markers and n= counts (V257-2)"
git add frontend/src/app/workspaces/analytics/tabs/r-distribution.ts frontend/src/app/workspaces/analytics/tabs/r-distribution.spec.ts
git commit -m "feat(ui): R distribution labels, mean, median and mean without the top trade (V257-2)"
```

### Task V257-2b: The overview draws the R distribution from its own endpoint

**Model:** sonnet — one panel's template and data source, with the replaced test cases written out.

**Files:**
- Modify: `frontend/src/app/workspaces/analytics/tabs/overview.ts`
- Modify (created by V252): `frontend/src/app/workspaces/analytics/tabs/overview.component.scss`
- Modify: `frontend/src/app/workspaces/analytics/tabs/overview.spec.ts`
- Modify: `frontend/src/app/workspaces/analytics/tabs/overview-label-basis.spec.ts` (store stub)

**Interfaces:**
- Consumes: V257-2 `rDistribution`, `binLabel`, `isLossBin`, `Histogram.markers`, `Histogram.showCounts`; V255-4 `AnalyticsStore.rHistogram`, `rHistogramError`, `reload('rHistogram')`; V257-1b `emptyScopeText`.
- Produces: `OverviewTab` protected `rDist: Signal<RDistribution | null>`; classes `.r-panel`, `.r-chart`, `.chart-caption` (with `.thin`; V257-3d reuses it) and the tab's `.sr-only`.

Rules (spec §2.2, §2.4; Handoff 4, 6): the overview stops reading `performance.distributions.r_multiples` (the server keeps sending it). `bins` may be `[]` and `n` 0: that is the empty state, not an error. A missing `performance` payload no longer affects this panel. The hidden table is the histogram's text alternative; the Table button still opens the visible one.

- [ ] **Step 1: Write the failing tests**

In `overview.spec.ts`, add to `storeStub`'s `base`, and in `overview-label-basis.spec.ts` to the `AnalyticsStore` stub after `equityCurveError: signal(null),`:

```ts
    rHistogram: signal<unknown>(null), rHistogramError: signal<string | null>(null),
```

Replace the whole `describe('R distribution on whole-R edges (v246 §A3)', …)` with:

```ts
describe('R distribution from /analytics/r-histogram (v255 §2.2)', () => {
  beforeEach(() => TestBed.resetTestingModule());

  const BINS = [
    { lo: null, hi: -2, n: 3 },
    ...Array.from({ length: 12 }, (_, i) => ({ lo: -2 + i * 0.5, hi: -1.5 + i * 0.5, n: i })),
    { lo: 4, hi: null, n: 5 },
  ];
  const payload = (over: Record<string, unknown> = {}) => ({
    bins: BINS, mean_r: 0.21, median_r: -0.1, mean_r_ex_top: 0.17, skipped_n: 0, as_of: '2026-08-02',
    scope: { ledger: 'main' }, n: 782, ...over,
  });
  const EMPTY = payload({ bins: [], n: 0, mean_r: null, median_r: null, mean_r_ex_top: null, as_of: null });
  function panel(over: Record<string, unknown> = {}) {
    const { fixture, el } = render({ rHistogram: signal(payload()), ...over });
    return { fixture, el: el.querySelector<HTMLElement>('.r-panel')! };
  }
  const labels = (el: HTMLElement) => [...el.querySelectorAll('sb-histogram .label')].map((l) => l.textContent);

  it('draws the fourteen bins with signed labels, counts and losses in coral', () => {
    const { el } = panel();
    expect(labels(el)).toHaveLength(14);
    expect([labels(el)[0], labels(el)[5], labels(el)[13]]).toEqual(['< −2R', '0 to +0.5R', '≥ +4R']);
    const counts = [...el.querySelectorAll('sb-histogram .count')].map((c) => c.textContent!.trim());
    expect([counts[0], counts[13]]).toEqual(['n=3', 'n=5']);
    const losses = [...el.querySelectorAll('.fill')].map((f) => f.classList.contains('negative'));
    expect(losses).toEqual([...Array(5).fill(true), ...Array(9).fill(false)]);
  });

  it('marks mean and median, and states N, ledger, basis and the mean without the top trade', () => {
    const { el } = panel();
    expect([...el.querySelectorAll('.marker-label')].map((m) => m.textContent)).toEqual(['mean +0.21R', 'median −0.10R']);
    const caption = el.querySelector('.chart-caption')!.textContent!;
    expect(caption).toContain('mean +0.21R · median −0.10R · N=782 · main ledger · realised, before tax; gross of fees');
    expect(caption).toContain('+0.17R without the top trade');
  });

  it('greys markers and caption below 30 and still draws the bars', () => {
    const { el } = panel({ rHistogram: signal(payload({ n: 12 })) });
    expect(el.querySelector('.chart-caption')!.classList).toContain('thin');
    expect(el.querySelector('.chart-caption')!.textContent).toContain('N=12, too few trades to judge');
    expect(el.querySelectorAll('.marker.muted')).toHaveLength(2);
    expect(labels(el)).toHaveLength(14);
  });

  it('no longer reads the whole-R buckets of the performance payload', () => {
    const src = readFileSync(join(process.cwd(), 'src/app/workspaces/analytics/tabs/overview.ts'), 'utf8');
    expect(src).not.toContain('r_multiples');
    expect(labels(panel({ performance: signal(null) }).el)).toHaveLength(14);
    TestBed.resetTestingModule();
    expect(panel({ rHistogram: signal(EMPTY) }).el.querySelector('sb-histogram')).toBeNull();
  });

  it('renders an empty scope as an answer: no bars, no table button, no error', () => {
    const { el } = panel({ rHistogram: signal(EMPTY) });
    expect(el.querySelector('sb-empty-state')!.textContent).toContain('No closed trades in this scope. Widen the dates or ledger.');
    expect(el.querySelector('sb-histogram, sb-panel-error, button.table')).toBeNull();
  });

  it('shows the figure skeleton while loading', () => {
    const { el } = panel({ rHistogram: signal(null) });
    expect(el.querySelector('sb-async[aria-busy="true"] .shape-figure')).not.toBeNull();
    expect(el.querySelector('sb-empty-state, sb-histogram')).toBeNull();
  });

  it('retries only its own panel, with or without an older answer', () => {
    for (const rHistogram of [signal<unknown>(null), signal<unknown>(payload())]) {
      TestBed.resetTestingModule();
      const reload = vi.fn();
      const { el } = panel({ rHistogram, rHistogramError: signal('boom'), reload });
      expect(el.querySelector('sb-histogram')).toBeNull();
      el.querySelector<HTMLButtonElement>('sb-panel-error .retry')!.click();
      expect(reload.mock.calls).toEqual([['rHistogram']]);
    }
  });

  it('names the chart and carries its numbers in a hidden table', () => {
    const { el } = panel();
    expect(el.querySelector('.r-chart')!.getAttribute('aria-label')).toBe('R distribution, N=782, mean +0.21R, median −0.10R');
    const rows = [...el.querySelectorAll('table.sr-only tbody tr')]
      .map((r) => [...r.children].map((c) => c.textContent!.trim()));
    expect(rows).toHaveLength(14);
    expect([rows[0], rows[13]]).toEqual([['< −2R', '3'], ['≥ +4R', '5']]);
  });

  it('opens the same rows in the visible table', () => {
    const { fixture, el } = panel();
    el.querySelector<HTMLButtonElement>('button.table')!.click();
    fixture.detectChanges();
    expect(el.querySelector('sb-data-table')!.textContent).toContain('−0.5 to 0R');
  });

  it('names the payload ledger', () => {
    const { el } = panel({ rHistogram: signal(payload({ scope: { ledger: 'both' } })) });
    expect(el.querySelector('.chart-caption')!.textContent).toContain('includes weak-ledger trades (unvalidated)');
  });
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/tabs/overview.spec.ts`
Expected: FAIL — no `.r-panel`.

- [ ] **Step 2: Wire the panel**

In `frontend/src/app/workspaces/analytics/tabs/overview.ts`:

1. The models import becomes `import { AnalyticsPerformance, AnalyticsUnit, RHistogramBin } from '../../../api/models';`; add `import { binLabel, isLossBin, rDistribution } from './r-distribution';`. Delete `type RBucketRow = HistogramBucket;`, `rBins` and `negativeBin`. `signed` stays imported (the Sharpe tile).
2. The R distribution panel becomes:

```html
      <sb-panel class="r-panel">
        <sb-panel-header title="R distribution" [n]="store.scopeN()" [tableable]="rDist() !== null" [(tableOpen)]="rTableOpen"
          [hint]="rDistributionHint" />
        @if (store.rHistogramError(); as error) {
          <sb-panel-error [message]="error" (retry)="store.reload('rHistogram')" />
        } @else if (store.rHistogram() === null) {
          <sb-async shape="figure" [loading]="true" [emptyTitle]="emptyScopeText" emptyReason="measured-zero" />
        } @else if (rDist(); as dist) {
          <p class="chart-caption" [class.thin]="dist.smallN">
            <span class="num">{{ dist.caption }}</span>
            @if (dist.exTop; as exTop) { <span class="ex-top num">{{ exTop }}</span> }
          </p>
          <div class="r-chart" role="group" [attr.aria-label]="dist.summary">
            <sb-histogram [bins]="dist.bins" [isNegative]="isLossBin" [markers]="dist.markers" [showCounts]="true" />
            <table class="sr-only">
              <caption>{{ dist.summary }}</caption>
              <thead><tr><th scope="col">R range</th><th scope="col">Trades</th></tr></thead>
              <tbody>
                @for (bin of dist.bins; track bin.label) {
                  <tr><th scope="row">{{ bin.label }}</th><td>{{ bin.count }}</td></tr>
                }
              </tbody>
            </table>
          </div>
          @if (rTableOpen()) {
            <sb-data-table [rows]="rRows()" [columns]="rColumns" [visible]="rVisible" [rowKey]="rRowKey" clientPaging="analytics-r-buckets" />
          }
        } @else {
          <sb-empty-state [title]="emptyScopeText" reason="measured-zero" />
        }
      </sb-panel>
```

3. In the class, `rDistributionHint` becomes

```ts
  protected readonly rDistributionHint =
    "Every closed trade's realised R in half-R bins; the two outer bins are open. The shape is the finding: a "
    + 'cluster of small losses with a tail of larger wins is a different book from a symmetric one. The mean '
    + `without the top trade shows how much one winner carries. ${PERFORMANCE_CAVEAT}`;
```

and in place of `rBins` / `negativeBin`:

```ts
  /** v255 §2.2: null while loading and for an empty scope. */
  protected readonly rDist = computed(() => {
    const histogram = this.store.rHistogram();
    return rDistribution(histogram, histogram?.scope.ledger ?? 'main');
  });
  protected readonly isLossBin = isLossBin;
```

4. The table view reads the same bins; its five members become

```ts
  protected readonly rRows = computed<RHistogramBin[]>(() => this.store.rHistogram()?.bins ?? []);
  protected readonly rColumns: ColumnDef<RHistogramBin>[] = [
    { key: 'range', header: 'R range', value: (row) => binLabel(row) },
    { key: 'count', header: 'Count', numeric: true, value: (row) => row.n },
  ];
  protected readonly rVisible = ['range', 'count'];
  protected readonly rRowKey = (row: RHistogramBin) => binLabel(row);
```

Add to `overview.component.scss` before the phone block:

```scss
/* v255 §2.2, §2.3: the caption wraps; the bars never widen the panel. */
.chart-caption { margin: 0 0 var(--space-8); font-size: var(--text-chip); overflow-wrap: anywhere; }
.ex-top { display: block; }
.r-chart { position: relative; min-width: 0; }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
```

- [ ] **Step 3: Run the task's specs**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/tabs/overview.spec.ts --include src/app/workspaces/analytics/tabs/overview-label-basis.spec.ts --include src/app/workspaces/analytics/analytics.spec.ts --include src/app/ui/histogram.spec.ts --include src/app/ui/async-coverage.spec.ts --include src/app/ui/breakpoint-guard.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/spacing.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/app/workspaces/analytics/tabs/overview.ts frontend/src/app/workspaces/analytics/tabs/overview.component.scss \
  frontend/src/app/workspaces/analytics/tabs/overview.spec.ts frontend/src/app/workspaces/analytics/tabs/overview-label-basis.spec.ts
git commit -m "feat(ui): overview R distribution in half-R bins with mean, median and ex-top mean (V257-2b)"
```
