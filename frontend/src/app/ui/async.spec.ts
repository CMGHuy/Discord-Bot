import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { TestBed } from '@angular/core/testing';
import { Component, provideZonelessChangeDetection } from '@angular/core';
import { beforeEach, describe, expect, it } from 'vitest';

import { FreshRequestService } from '../api/fresh-request.service';
import { PageMemoryService } from '../routing/page-memory.service';
import { asyncInputs, Async, priceClock, BAR_WIDTHS, barWidth, skeletonGrid, skeletonSize, type AsyncEmptyReason, type SkeletonShape, type SkeletonSize } from './async';
import { componentCss, ruleBody } from './testing/component-css';

@Component({
  imports: [Async],
  template: `
    <sb-async
      [loading]="loading"
      [error]="error"
      [empty]="empty"
      [emptyReason]="reason"
      [emptyTitle]="'No closed trades'"
      [emptyWhen]="'Trades appear here once one closes.'"
      [refreshing]="refreshing" [stale]="stale" [asOf]="asOf"
      [shape]="shape"
      [size]="size ?? { rows: 3, cols: cols }"
      [announce]="announce"
      (retry)="retried = retried + 1; onRetried()"
    >
      <p class="content">loaded</p>
    </sb-async>
  `,
})
class Host {
  loading = false;
  error: string | null = null;
  empty = false;
  reason: AsyncEmptyReason = 'no-data-yet';
  refreshing = false;
  stale = false;
  asOf: string | null = null;
  announce: string | null = null;
  retried = 0;
  onRetried: () => void = () => undefined;
  shape: SkeletonShape = 'table';
  cols = 2;
  size: SkeletonSize | null = null;
}

function render(patch: Partial<Host> = {}) {
  const f = TestBed.createComponent(Host);
  Object.assign(f.componentInstance, patch);
  f.detectChanges();
  return { f, el: f.nativeElement as HTMLElement };
}

describe('Async', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  it('shows the content when there is nothing wrong', () => {
    const { el } = render();
    expect(el.querySelector('.content')).toBeTruthy();
    expect(el.querySelector('.skeleton')).toBeNull();
  });

  it('shows a shaped skeleton while loading, not a spinner', () => {
    const { el } = render({ loading: true });
    expect(el.querySelectorAll('.skeleton-row').length).toBe(3);
    expect(el.querySelectorAll('.skeleton-row')[0].children.length).toBe(2);
    expect(el.querySelector('.content')).toBeNull();
  });

  it('marks itself busy while loading', () => {
    const { el } = render({ loading: true });
    expect(el.querySelector('sb-async')!.getAttribute('aria-busy')).toBe('true');
  });

  it('shows the error and offers a retry that emits', () => {
    const { f, el } = render({ error: 'Request failed' });
    expect(el.textContent).toContain('Request failed');
    el.querySelector<HTMLButtonElement>('.retry')!.click();
    expect(f.componentInstance.retried).toBe(1);
  });

  it('distinguishes a measured zero from missing data', () => {
    expect(render({ empty: true, reason: 'no-data-yet' }).el.textContent)
      .toContain('Awaiting data');
    expect(render({ empty: true, reason: 'measured-zero' }).el.textContent)
      .toContain('Result: 0');
  });

  it('says when the data will appear, under the title (v277 §2.5)', () => {
    const { el } = render({ empty: true });
    const reason = el.querySelector('sb-empty-state .empty-reason');
    expect(reason).not.toBeNull();
    expect(reason!.textContent!.trim()).toBe('Trades appear here once one closes.');
  });

  it('prefers error over loading, and loading over empty', () => {
    const { el } = render({ error: 'boom', loading: true, empty: true });
    expect(el.textContent).toContain('boom');
    expect(el.querySelector('.skeleton')).toBeNull();
  });

  it('exposes one polite live region for pushed updates', () => {
    const { el } = render();
    const region = el.querySelector('[aria-live]')!;
    expect(region.getAttribute('aria-live')).toBe('polite');
    expect(el.querySelectorAll('[aria-live]').length).toBe(1);
  });

  it('announces only what the caller gives it', () => {
    const { el } = render({ announce: '3 trades updated' });
    expect(el.querySelector('[aria-live]')!.textContent).toContain('3 trades updated');
  });
});

/* Spec v168 §3 #4: the skeleton was already shaped (rows x cols); v168 swaps
 * its pulse for a moving shimmer and adds `shape` for placeholders that are
 * not tables. Every cell keeps the table-row height, so nothing reflows when
 * the content replaces it. */
describe('Async skeleton shapes (v168 #4)', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  const cells = (row: Element) => [...row.querySelectorAll('.skeleton-cell')];

  it('draws the table shape as rows of cells', () => {
    const { el } = render({ loading: true });
    const skeleton = el.querySelector('.skeleton')!;
    expect(skeleton.classList).toContain('shape-table');
    expect(el.querySelectorAll('.skeleton-row').length).toBe(3);
    for (const row of el.querySelectorAll('.skeleton-row')) expect(cells(row).length).toBe(2);
  });

  it('draws a panel as a heading bar over full-width rows', () => {
    const { el } = render({ loading: true, shape: 'panel' });
    const rows = [...el.querySelectorAll('.skeleton-row')];
    expect(el.querySelector('.skeleton')!.classList).toContain('shape-panel');
    expect(rows.length).toBe(3);
    expect(cells(rows[0]).map((cell) => cell.className)).toEqual(['skeleton-cell head']);
    expect(rows.slice(1).map((row) => cells(row).length)).toEqual([1, 1]);
  });

  it('draws a figure as a label over a value', () => {
    const { el } = render({ loading: true, shape: 'figure' });
    const rows = [...el.querySelectorAll('.skeleton-row')];
    expect(el.querySelector('.skeleton')!.classList).toContain('shape-figure');
    expect(rows.map((row) => cells(row).map((cell) => cell.className))).toEqual([
      ['skeleton-cell label'],
      ['skeleton-cell value'],
    ]);
  });

  it('keeps aria-busy and the live region whatever the shape', () => {
    const { el } = render({ loading: true, shape: 'figure', announce: 'Loading' });
    expect(el.querySelector('sb-async')!.getAttribute('aria-busy')).toBe('true');
    expect(el.querySelectorAll('[aria-live]').length).toBe(1);
    expect(el.querySelector('.skeleton')!.getAttribute('aria-hidden')).toBe('true');
  });

  it('computes the grid as a pure table of shapes', () => {
    expect(skeletonGrid('table', 2, 3)).toEqual([['', '', ''], ['', '', '']]);
    expect(skeletonGrid('panel', 3, 4)).toEqual([['head'], [''], ['']]);
    expect(skeletonGrid('panel', 1, 4)).toEqual([['head']]);
    expect(skeletonGrid('figure', 6, 4)).toEqual([['label'], ['value']]);
  });

  /* v186 D5: thin bars by column index, a 'tiles' shape on the strip grid,
   * and a quiet opacity pulse in place of the shimmer. */
  const barWidths = (row: Element) =>
    cells(row).map((cell) => (cell as HTMLElement).style.getPropertyValue('--bar-w'));

  it('sizes the bars by column index: 40, 65, 30, 55 per cent, repeating', () => {
    expect([...BAR_WIDTHS]).toEqual(['40%', '65%', '30%', '55%']);
    expect([0, 1, 2, 3, 4, 5, 8].map(barWidth)).toEqual(['40%', '65%', '30%', '55%', '40%', '65%', '40%']);
  });

  it('gives a 4-column grid the four widths on every row', () => {
    const { el } = render({ loading: true, cols: 4 });
    const rows = [...el.querySelectorAll('.skeleton-row')];
    expect(rows.length).toBe(3);
    for (const row of rows) expect(barWidths(row)).toEqual(['40%', '65%', '30%', '55%']);
  });

  it('repeats the sequence across a 6-column grid', () => {
    const { el } = render({ loading: true, cols: 6 });
    for (const row of el.querySelectorAll('.skeleton-row')) {
      expect(barWidths(row)).toEqual(['40%', '65%', '30%', '55%', '40%', '65%']);
    }
  });

  it('keeps the cell classes exact while it sets the bar width', () => {
    const { el } = render({ loading: true, shape: 'figure' });
    const label = el.querySelector('.skeleton-cell.label') as HTMLElement;
    expect(label.className).toBe('skeleton-cell label');
    expect(label.style.getPropertyValue('--bar-w')).toBe('40%');
  });

  it('draws tiles as label and value bars on the strip grid', () => {
    const { el } = render({ loading: true, shape: 'tiles', size: { n: 6 } });
    const skeleton = el.querySelector('.skeleton')!;
    expect(skeleton.classList).toContain('shape-tiles');
    expect(skeleton.getAttribute('aria-hidden')).toBe('true');
    expect(el.querySelector('.skeleton-row')).toBeNull();
    const grid = skeleton.querySelector(':scope > .sb-strip-grid') as HTMLElement;
    expect(grid.classList).toContain('sb-strip-fixed');
    expect(grid.style.getPropertyValue('--strip-cols')).toBe('6');
    const tiles = [...grid.querySelectorAll(':scope > .skeleton-tile')];
    expect(tiles.length).toBe(6); // size.n
    for (const tile of tiles) {
      expect([...tile.children].map((bar) => bar.className)).toEqual(['skeleton-bar label', 'skeleton-bar value']);
    }
  });

  it('keeps aria-busy and the one live region for tiles', () => {
    const { el } = render({ loading: true, shape: 'tiles', announce: 'Loading' });
    expect(el.querySelector('sb-async')!.getAttribute('aria-busy')).toBe('true');
    expect(el.querySelectorAll('[aria-live]').length).toBe(1);
  });

  it('keeps each cell a table row tall and moves the paint onto a thin bar (source text)', () => {
    const sourceCss = componentCss('app/ui/async.ts');
    const cell = sourceCss.match(/\.skeleton-cell\s*\{[^}]*\}/)![0];
    expect(cell).toContain('height: var(--control-h);');
    expect(cell).not.toContain('animation');
    expect(cell).not.toContain('background');
    const bar = sourceCss.match(/\.skeleton-cell::before,\s*\.skeleton-bar\s*\{[^}]*\}/)![0];
    expect(bar).toContain('height: 8px;');
    expect(bar).toContain('border-radius: var(--radius-sm);');
    // v277 §2.5: the skeleton keeps its shape and loses its shimmer.
    expect(bar).toContain('background-color: var(--border-strong);');
    expect(bar).not.toMatch(/animation|background-image|background-size|gradient/);
    expect(sourceCss.match(/\.skeleton-cell::before\s*\{[^}]*\}/)![0]).toContain('width: var(--bar-w, 60%);');
    expect(sourceCss.match(/\.skeleton-bar\.label\s*\{[^}]*\}/)![0]).toContain('width: 35%;');
    expect(sourceCss.match(/\.skeleton-bar\.value\s*\{[^}]*\}/)![0]).toContain('width: 60%;');
    expect(sourceCss).not.toContain('sb-skeleton-pulse');
    expect(sourceCss).not.toContain('sb-pulse-soft');
  });
});

describe('asyncInputs', () => {
  const src = (data: unknown, loading: boolean, error: string | null) =>
    ({ data: () => data as never, loading: () => loading, error: () => error });
  const opts = { isEmpty: (d: unknown[]) => d.length === 0 };
  const pricedAt = new Date(2026, 7, 23, 9, 5, 7).toISOString();
  const priced = { ...opts, priceTime: () => pricedAt };
  const none = { loading: false, error: null, empty: false, refreshing: false, stale: false, asOf: null };

  it('reports a first-load failure as an error, a refetch failure as stale', () => {
    expect(asyncInputs(src(null, false, 'boom'), opts)).toEqual({ ...none, error: 'boom' });
    expect(asyncInputs(src([1], false, 'boom'), opts)).toEqual({ ...none, stale: true });
  });

  it('reports loading while nothing is shown, refreshing once something is', () => {
    expect(asyncInputs(src(null, true, null), opts)).toEqual({ ...none, loading: true });
    // A background refresh must not blank a screen the reader is reading.
    expect(asyncInputs(src([1], true, null), opts)).toEqual({ ...none, refreshing: true });
    expect(asyncInputs(src([1], true, 'boom'), opts)).toEqual({ ...none, refreshing: true, stale: true });
  });

  it('reports empty only once data has actually arrived', () => {
    expect(asyncInputs(src(null, false, null), opts).empty).toBe(false);
    expect(asyncInputs(src([], false, null), opts).empty).toBe(true);
  });

  it('names the payload price time; none without priceTime, a null one or data', () => {
    expect(asyncInputs(src([1], true, null), priced).asOf).toBe('09:05:07');
    expect(asyncInputs(src([1], false, 'boom'), priced).asOf).toBe('09:05:07');
    expect(asyncInputs(src([1], true, null), opts).asOf).toBeNull();
    expect(asyncInputs(src([1], true, null), { ...opts, priceTime: () => null }).asOf).toBeNull();
    let asked = false;
    asyncInputs(src(null, true, null), { ...opts, priceTime: () => { asked = true; return pricedAt; } });
    expect(asked).toBe(false);
  });

});

describe('Async beside the as-of mark (v249)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));
  const busy = (el: HTMLElement) => el.querySelector('sb-async')!.getAttribute('aria-busy');

  it('stays quiet while the mark says updating: no chip, no spinner, no aria-busy', () => {
    TestBed.inject(PageMemoryService).showServed('/trades', Date.now());
    const { el } = render({ refreshing: true, asOf: '14:32:05' });
    expect(el.querySelector('.refresh-chip')).toBeNull();
    expect(busy(el)).toBeNull();
    expect(el.querySelector('.content')!.textContent).toContain('loaded');
  });

  it('hides its own retry bar and chip while the mark says refresh failed, so the mark has the only Retry', () => {
    const memory = TestBed.inject(PageMemoryService);
    memory.showServed('/trades', Date.now());
    memory.settleServed('/trades', false);
    const { el } = render({ stale: true });
    expect(el.querySelector('.retry-bar')).toBeNull();
    expect(el.querySelector('.refresh-chip')).toBeNull();
    expect(el.querySelector('.content.stale')).toBeNull();
  });

  it('is unchanged with no mark, and a failed region still shows its bar while the mark merely says updating', () => {
    const plain = render({ refreshing: true });
    expect(plain.el.querySelector('.refresh-chip')).not.toBeNull();
    expect(busy(plain.el)).toBe('true');
    TestBed.inject(PageMemoryService).showServed('/trades', Date.now());
    const failedRegion = render({ stale: true }).el;
    expect(failedRegion.querySelector('.retry-bar')).not.toBeNull();
  });

  it('comes back when the mark clears', () => {
    const memory = TestBed.inject(PageMemoryService);
    memory.showServed('/trades', Date.now());
    const { f, el } = render({ refreshing: true });
    expect(el.querySelector('.refresh-chip')).toBeNull();
    memory.clearServed();
    f.detectChanges();
    expect(el.querySelector('.refresh-chip')).not.toBeNull();
  });
});

describe('priceClock (v253 §3)', () => {
  it('reads an ISO instant as local zero-padded HH:MM:SS; null for null, empty, junk', () => {
    expect(priceClock(new Date(2026, 0, 2, 3, 4, 5).toISOString())).toBe('03:04:05');
    expect(priceClock(new Date(2026, 10, 27, 23, 59, 59).toISOString())).toBe('23:59:59');
    for (const bad of [null, '', 'not a time']) expect(priceClock(bad)).toBeNull();
  });
});

describe('Async refresh in place (v253 §3)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));
  const chip = (el: HTMLElement) => el.querySelector('.refresh-chip');
  const text = (el: HTMLElement) => el.querySelector('.refresh-chip .refresh-text')?.textContent?.trim();
  const spin = (el: HTMLElement) => el.querySelector('.refresh-chip sb-spinner');

  it('keeps the data and shows a hidden 12px spinner with the price time while refreshing', () => {
    const { el } = render({ refreshing: true, asOf: '14:32:05' });
    expect(el.querySelector('.content')).not.toBeNull();
    expect(el.querySelector('.skeleton, sb-load-bar, .retry-bar')).toBeNull();
    expect(text(el)).toBe('as of 14:32:05');
    expect(chip(el)!.classList.contains('stale')).toBe(false);
    expect(spin(el)!.getAttribute('aria-hidden')).toBe('true');
    expect(el.querySelector('sb-async')!.getAttribute('aria-busy')).toBe('true');
  });

  it('reads "updating" / "not updated" with no price time; no chip once settled', () => {
    expect(text(render({ refreshing: true }).el)).toBe('updating');
    expect(text(render({ stale: true }).el)).toBe('not updated');
    const settled = render({ asOf: '14:32:05' }).el;
    expect(chip(settled)).toBeNull();
    expect(settled.querySelector('sb-async')!.getAttribute('aria-busy')).toBeNull();
  });

  it('keeps the data dimmed after a failed refresh, mutes the chip and offers Retry', () => {
    const { f, el } = render({ stale: true, asOf: '14:32:05' });
    expect(el.querySelector('.content.stale')).not.toBeNull();
    expect(chip(el)!.classList.contains('stale')).toBe(true);
    expect(text(el)).toBe('as of 14:32:05');
    expect(spin(el)).toBeNull();
    const bar = el.querySelector('.retry-bar')!;
    expect(bar.getAttribute('role')).toBe('alert');
    expect(bar.textContent).toContain('Refresh failed');
    expect(bar.querySelector('.retry-text sb-icon.glyph')).not.toBeNull();
    bar.querySelector<HTMLButtonElement>('.retry')!.click();
    expect(f.componentInstance.retried).toBe(1);
    expect(spin(render({ stale: true, refreshing: true }).el)).not.toBeNull();
  });

  it('leaves the first load, the empty state and the error state alone', () => {
    expect(chip(render({ loading: true, refreshing: true }).el)).toBeNull();
    expect(chip(render({ empty: true, refreshing: true }).el)).toBeNull();
    const failed = render({ error: 'boom', stale: true }).el;
    expect(failed.querySelector('.failed')).not.toBeNull();
    expect(failed.querySelector('.retry-bar, .content')).toBeNull();
  });

  it('places the chip top-right from 640px and on its own line on phone (source text)', () => {
    const css = componentCss('app/ui/async.ts');
    expect(ruleBody(css, '.refresh-chip')).toMatch(/position: absolute;[\s\S]*right: 0;[\s\S]*--spinner-size: 12px;/);
    expect(css.slice(css.indexOf('@media (max-width: 639px)'))).toMatch(/\.refresh-chip\s*\{[^}]*position: static;/);
    expect(ruleBody(css, '.refresh-chip.stale')).toContain('color: var(--text-muted);');
    expect(ruleBody(css, '.refresh-chip.stale')).not.toContain('--warn');
    expect(ruleBody(css, '.retry-bar')).toContain('var(--warn)');
    expect(ruleBody(css, '.retry-bar .retry')).toContain('min-height: max(var(--control-h), var(--hit-min));');
    expect(css).not.toMatch(/stale-badge|color-mix\(/);
  });

  it('lets clicks through the floating refresh chip to the header controls under it (source text)', () => {
    expect(ruleBody(componentCss('app/ui/async.ts'), '.refresh-chip')).toContain('pointer-events: none;');
  });

  it('takes the stale chip into the flow, so it never covers the Retry bar under it (source text)', () => {
    const stale = ruleBody(componentCss('app/ui/async.ts'), '.refresh-chip.stale');
    expect(stale).toContain('position: static;');
    expect(stale).toContain('width: fit-content;');
    expect(stale).toContain('margin-bottom: var(--space-6);');
  });
});

describe('asyncInputs retry', () => {
  it('emits Retry inside markFresh, so the reload it triggers is fresh (v171 D2)', () => {
    const fresh = TestBed.inject(FreshRequestService);
    const { f, el } = render({ error: 'The admin could not be reached.' });
    let markingDuringRetry: boolean | null = null;
    f.componentInstance.onRetried = () => { markingDuringRetry = fresh.isMarking(); };
    (el.querySelector('button.retry') as HTMLButtonElement).click();
    expect(f.componentInstance.retried).toBe(1);
    expect(markingDuringRetry).toBe(true);
    expect(fresh.isMarking()).toBe(false);
  });
});

/* v195 Phase 2: empty, loading and error each have one style, rendered in
 * the panel body. sb-async keeps the classes the workspace specs query
 * (.failed, .retry) and draws them exactly as sb-panel-error does; its
 * empty branch is sb-empty-state, reason included. */
describe('one empty, loading and error style (v195 Phase 2)', () => {
  const ASYNC_STYLES = componentCss('app/ui/async.ts').replace(/\/\*[\s\S]*?\*\//g, '');
  const PANEL_ERROR_CSS = componentCss('app/ui/panel-error.ts').replace(/\/\*[\s\S]*?\*\//g, '');
  const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const ruleIn = (source: string, selector: string) =>
    source.match(new RegExp(`\\n\\s*${esc(selector)}\\s*\\{[^}]*\\}`))?.[0] ?? '';
  const declarations = (rule: string) =>
    rule.slice(rule.indexOf('{') + 1, rule.lastIndexOf('}')).split(';').map((d) => d.trim()).filter(Boolean).sort();

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  it("draws sb-async's error and Retry exactly like sb-panel-error's", () => {
    const error = ruleIn(PANEL_ERROR_CSS, '.error');
    expect(error).toContain('border-left: 2px solid var(--neg);');
    expect(error).toContain('background: var(--neg-soft);');
    expect(error).not.toContain('dashed');
    expect(declarations(ruleIn(ASYNC_STYLES, '.failed'))).toEqual(declarations(error));
    for (const selector of ['.retry', '.retry:hover']) {
      const own = ruleIn(ASYNC_STYLES, selector);
      const panel = ruleIn(PANEL_ERROR_CSS, selector);
      // Two absent rules would compare equal, so both must be found first.
      expect(own, `sb-async ${selector}`).not.toBe('');
      expect(panel, `sb-panel-error ${selector}`).not.toBe('');
      expect(declarations(own), selector).toEqual(declarations(panel));
    }
  });

  it('renders its empty state through sb-empty-state, kind included, and styles no second one', () => {
    const { el } = render({ empty: true, reason: 'measured-zero' });
    const kinds = [...el.querySelectorAll('.empty-kind')];
    expect(kinds).toHaveLength(1);
    expect(kinds[0].closest('sb-empty-state')).not.toBeNull();
    expect(kinds[0].textContent!.trim()).toBe('Result: 0');
    expect(ASYNC_STYLES).not.toMatch(/\.empty-wrap|\.empty-kind\b|\.reason\b/);
  });

  it('paints skeleton bars in the strong rule colour and mixes none', () => {
    const bar = ASYNC_STYLES.match(/\.skeleton-cell::before,\s*\.skeleton-bar\s*\{[^}]*\}/)![0];
    expect(bar).toContain('background-color: var(--border-strong);');
    expect(ASYNC_STYLES).not.toContain('color-mix(');
  });

  it('pads a tiles skeleton like the KPI cell it stands in for (V195-11)', () => {
    expect(ruleIn(ASYNC_STYLES, '.skeleton-tile')).toContain('padding: var(--space-10) var(--panel-pad);');
  });
});

describe('skeletonSize (v253 §3)', () => {
  it('defaults to 6 rows of 4 cells, and 4 tiles', () => {
    expect(skeletonSize('table', {})).toEqual({ rows: 6, cols: 4, n: 4 });
    expect(skeletonSize('tiles', {})).toEqual({ rows: 1, cols: 4, n: 4 });
  });

  // Merged (v268) from "keeps a table at the size it is given" and "floors a fractional size".
  it.each([
    { case: 'keeps a table at the size it is given', input: { rows: 3, cols: 7 }, expected: { rows: 3, cols: 7, n: 4 } },
    { case: 'floors a fractional size', input: { rows: 2.9, cols: 3.2 }, expected: { rows: 2, cols: 3, n: 4 } },
  ])('sizes a table skeleton: $case', ({ input, expected }) => {
    expect(skeletonSize('table', input)).toEqual(expected);
  });

  it('normalises each shape to what it draws', () => {
    expect(skeletonSize('panel', { rows: 5, cols: 9 })).toEqual({ rows: 5, cols: 1, n: 4 });
    expect(skeletonSize('figure', { rows: 9, cols: 9 })).toEqual({ rows: 2, cols: 1, n: 4 });
    expect(skeletonSize('tiles', { rows: 3, cols: 2, n: 7 })).toEqual({ rows: 1, cols: 7, n: 7 });
  });

  it('falls back on zero, negative, fractional-below-one and non-finite values', () => {
    expect(skeletonSize('table', { rows: 0, cols: -2, n: Number.NaN })).toEqual({ rows: 6, cols: 4, n: 4 });
    expect(skeletonSize('table', { rows: 0.5, cols: Number.POSITIVE_INFINITY })).toEqual({ rows: 6, cols: 4, n: 4 });
  });
});

describe('Async first load: top bar and size (v253 §3)', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  it('draws the top bar over the skeleton for every shape', () => {
    for (const shape of ['table', 'panel', 'figure', 'tiles'] as const) {
      const { el } = render({ loading: true, shape });
      const bar = el.querySelector('sb-async > sb-load-bar.load-bar');
      expect(bar, shape).not.toBeNull();
      expect(bar!.getAttribute('role'), shape).toBe('progressbar');
      expect(el.querySelector('.skeleton'), shape).not.toBeNull();
    }
  });

  it('draws no top bar with content, an error or an empty state', () => {
    for (const patch of [{}, { error: 'Request failed' }, { empty: true }]) {
      expect(render(patch).el.querySelector('sb-load-bar'), JSON.stringify(patch)).toBeNull();
    }
  });

  it('sizes a table skeleton from size', () => {
    const { el } = render({ loading: true, size: { rows: 5, cols: 3 } });
    const rows = el.querySelectorAll('.skeleton-row');
    expect(rows.length).toBe(5);
    expect(rows[0].querySelectorAll('.skeleton-cell').length).toBe(3);
  });

  it('draws the 6 x 4 default when size names nothing', () => {
    const { el } = render({ loading: true, size: {} });
    const rows = el.querySelectorAll('.skeleton-row');
    expect(rows.length).toBe(6);
    expect(rows[0].querySelectorAll('.skeleton-cell').length).toBe(4);
  });

  it('sizes tiles from size.n alone, whatever rows and cols say', () => {
    const { el } = render({ loading: true, shape: 'tiles', size: { rows: 9, cols: 2, n: 3 } });
    const grid = el.querySelector('.sb-strip-grid') as HTMLElement;
    expect(grid.querySelectorAll('.skeleton-tile').length).toBe(3);
    expect(grid.style.getPropertyValue('--strip-cols')).toBe('3');
  });

  it('requires shape and has no rows or cols input any more (source text)', () => {
    const src = readFileSync(join(process.cwd(), 'src/app/ui/async.ts'), 'utf8');
    expect(src).toContain('readonly shape = input.required<SkeletonShape>();');
    expect(src).not.toMatch(/skeleton(?:Rows|Cols)/);
  });

  it('requires the when-sentence: no caller can leave it out (v277 §2.5, source text)', () => {
    const src = readFileSync(join(process.cwd(), 'src/app/ui/async.ts'), 'utf8');
    expect(src).toContain('readonly emptyWhen = input.required<string>();');
    expect(src).not.toContain("input<string>('')");
    expect(src).not.toContain('Optional only until V277-42');
  });

  it('draws n tiles, 4 by default', () => {
    const { el } = render({ loading: true, shape: 'tiles' });
    const grid = el.querySelector('.sb-strip-grid') as HTMLElement;
    expect(grid.querySelectorAll('.skeleton-tile').length).toBe(4);
    expect(grid.style.getPropertyValue('--strip-cols')).toBe('4');
  });
});
