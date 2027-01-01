import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { Histogram, HistogramBin, HistogramMarker } from './histogram';
import { SVG_CHART_TOKENS } from './chart/chart-theme';
import { componentCss, ruleBody } from './testing/component-css';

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
    fixture.componentRef.setInput('unit', 'trades');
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

/* SR51 — extracted from the Analytics workspace while adding the grid results,
 * because SR54 needs the same shape twice more (the P&L distribution and the
 * holding-period distribution) and because Analytics' component stylesheet was
 * over its 4 kB budget with it inline.
 *
 * The one behaviour worth pinning is the scaling. Against the TOTAL rather than
 * the tallest bin, a bin holding two observations out of ninety is two percent
 * of the track and invisible — and in a P&L distribution that tail is the
 * finding.
 */

function render(
  bins: HistogramBin[],
  opts?: { max?: number; referenceLine?: number },
) {
  const fixture = TestBed.createComponent(Histogram);
  fixture.componentRef.setInput('bins', bins);
  fixture.componentRef.setInput('unit', 'trades');
  if (opts?.max !== undefined) fixture.componentRef.setInput('max', opts.max);
  if (opts?.referenceLine !== undefined) {
    fixture.componentRef.setInput('referenceLine', opts.referenceLine);
  }
  fixture.detectChanges();
  return fixture.nativeElement as HTMLElement;
}

const widths = (element: HTMLElement) =>
  [...element.querySelectorAll('.fill')].map((fill) =>
    (fill as HTMLElement).style.width,
  );

describe('Histogram', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  it('scales against the tallest bin, not the total', () => {
    const element = render([
      { label: '0.0R', count: 90 },
      { label: '+2.0R', count: 2 },
    ]);
    // Against the total the second bar would be ~2%. Against the tallest bin
    // it is ~2.2% — still small, but it is drawn, and it is the tail.
    expect(widths(element)[0]).toBe('100%');
    expect(parseFloat(widths(element)[1])).toBeCloseTo(2.22, 1);
  });

  it('draws every bar at full width when all bins are equal', () => {
    expect(widths(render([
      { label: 'a', count: 3 },
      { label: 'b', count: 3 },
    ]))).toEqual(['100%', '100%']);
  });

  it('does not divide by zero on an all-empty set of bins', () => {
    // A bin with a zero count is a real thing to render — it says "nothing
    // landed here", which is different from the bin not existing.
    expect(widths(render([{ label: 'a', count: 0 }]))).toEqual(['0%']);
  });

  // Merged (v268) from "marks a negative bin by its label sign, by default" and "marks a bin
  // led by the true minus sign (U+2212) as negative too".
  it.each([
    { case: 'a negative bin by its label sign, by default', negative: '-1.0R', positive: '+1.0R' },
    { case: 'a bin led by the true minus sign (U+2212) as negative too', negative: '−1.0R', positive: '1.0R' },
  ])('marks $case', ({ negative, positive }) => {
    const element = render([
      { label: negative, count: 4 },
      { label: positive, count: 4 },
    ]);
    const fills = element.querySelectorAll('.fill');
    expect(fills[0].classList.contains('negative')).toBe(true);
    expect(fills[1].classList.contains('negative')).toBe(false);
  });

  it('takes the caller own predicate for scales that are not signed', () => {
    const fixture = TestBed.createComponent(Histogram);
    fixture.componentRef.setInput('bins', [{ label: '0-2 days', count: 1 }]);
    fixture.componentRef.setInput('isNegative', () => true);
    fixture.componentRef.setInput('unit', 'trades');
    fixture.detectChanges();

    const fill = (fixture.nativeElement as HTMLElement).querySelector('.fill');
    expect(fill?.classList.contains('negative')).toBe(true);
  });

  it('renders the label and the count for every bin', () => {
    const text = render([{ label: '+0.5R', count: 7 }]).textContent ?? '';
    expect(text).toContain('+0.5R');
    expect(text).toContain('7');
  });

  it('renders nothing at all for no bins', () => {
    expect(render([]).querySelectorAll('li')).toHaveLength(0);
  });

  it('scales against a fixed max when one is given', () => {
    // Two deciles at 60% and 85% win rate must scale against 100, not against
    // each other -- against each other, 60 would render as a near-empty bar
    // relative to 85, which understates a genuinely bad decile.
    const element = render(
      [{ label: 'D1', count: 60 }, { label: 'D10', count: 85 }],
      { max: 100 },
    );
    expect(widths(element)[0]).toBe('60%');
    expect(widths(element)[1]).toBe('85%');
  });

  it('draws a reference line at the given value against the active scale', () => {
    const element = render([{ label: 'D1', count: 60 }], { max: 100, referenceLine: 80 });
    const line = element.querySelector('.reference-line') as HTMLElement | null;
    expect(line).not.toBeNull();
    expect(line?.style.left).toBe('80%');
  });

  it('draws no reference line when none is given', () => {
    expect(render([{ label: 'a', count: 10 }]).querySelector('.reference-line')).toBeNull();
  });
});

describe('histogram label overflow', () => {
  const label = ruleBody(componentCss('app/ui/histogram.ts'), '.label');

  it('lets the label shrink below its content width', () => {
    // A grid item's automatic minimum is min-content. Without min-width: 0
    // a long label pushes the bar column out of the panel instead of
    // ellipsising -- and every caller builds labels longer than the 4rem
    // track (strategy-contribution.ts, exit-quality.ts).
    expect(label).toMatch(/min-width:\s*0/);
    expect(label).toMatch(/text-overflow:\s*ellipsis/);
    expect(label).toMatch(/overflow:\s*hidden/);
  });
});

describe('Histogram containment (v179 §3.3)', () => {
  it('has a host that can shrink inside a grid track', () => {
    expect(ruleBody(componentCss('app/ui/histogram.ts'), ':host')).toBe('display: block; min-width: 0;');
  });
});

describe('Histogram reads SVG_CHART_TOKENS (v246 §A3; v252: as the names they hold)', () => {
  const src = readFileSync(join(process.cwd(), 'src/app/ui/histogram.ts'), 'utf8');
  const css = componentCss('app/ui/histogram.ts');

  it('binds the bar gap and the thin stroke from the tokens onto its host', () => {
    expect(src).toMatch(/import \{[^}]*SVG_CHART_TOKENS[^}]*\} from '\.\/chart\/chart-theme'/);
    expect(src).toMatch(/'\[style\.--chart-bar-gap\]':\s*'chartBarGap'/);
    expect(src).toMatch(/'\[style\.--chart-stroke-thin\]':\s*'chartStrokeThin'/);
    expect(src).toMatch(/chartBarGap\s*=\s*SVG_CHART_TOKENS\.barGap\b/);
    expect(src).toMatch(/chartStrokeThin\s*=\s*SVG_CHART_TOKENS\.strokeWidthThin\b/);
    expect(css).not.toMatch(/gap: 2px|border-left: 1px/);
  });

  it('colours gains and losses, rounds bars and spaces them from the tokens', () => {
    expect(ruleBody(css, '.fill')).toContain(`background: var(${SVG_CHART_TOKENS.pos}); border-radius: var(${SVG_CHART_TOKENS.barRadius});`);
    expect(ruleBody(css, '.fill.negative')).toBe(`background: var(${SVG_CHART_TOKENS.neg});`);
    expect(ruleBody(css, 'ul')).toBe('display: grid; gap: calc(var(--chart-bar-gap) * 1px); list-style: none;');
  });

  it('writes bin labels in the axis-text ink at the label size', () => {
    expect(ruleBody(css, '.label')).toContain(`color: var(${SVG_CHART_TOKENS.axisText}); font-size: var(${SVG_CHART_TOKENS.labelSize});`);
  });
});

describe('histogram marker layer row (V257)', () => {
  const css = componentCss('app/ui/histogram.ts');

  it('puts the bar list on row 1 whether or not counts are shown', () => {
    // The marker layer and .track-col share row 1; a list left to
    // auto-place drops to row 2 and the markers collapse.
    expect(ruleBody(css, '.wrap > ul')).toMatch(/grid-row:\s*1/);
    expect(css).not.toMatch(/\.counted\s+\.wrap\s*>\s*ul/);
  });
});

describe('Histogram label column (v277)', () => {
  it('fits a nine-character mono label: six text steps wide, in the list and the line layer', () => {
    const css = componentCss('app/ui/histogram.ts');
    expect(css).toMatch(/--hist-label:\s*calc\(6 \* var\(--text-micro\)\)/);
    for (const selector of ['.wrap', 'li']) {
      expect(ruleBody(css, selector)).toContain('grid-template-columns: var(--hist-label) 1fr 2.5rem;');
    }
  });
});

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
