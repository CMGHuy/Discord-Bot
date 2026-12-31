import { provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { TapeRow } from '../api/models';
import { MarketIndexStore } from '../stores/market-index.store';
import { Viewport, ViewportService } from '../ui/breakpoints';
import { num, pct } from '../ui/format';
import { componentCss, ruleBody } from '../ui/testing/component-css';
import { viewportStub } from '../ui/testing/viewport-stub';
import { BAR_INDEX_FLOOR, BarIndices } from './bar-indices';

const row = (symbol: string, price: number | null, change_pct: number | null, extra: Partial<TapeRow> = {}) =>
  ({ symbol, price, change_pct, context_kind: null, context_label: null, sort_rank: 2, ...extra }) as TapeRow;
const ROWS = [row('^GSPC', 5812.4, 0.42), row('^NDX', 20511.3, -0.31), row('^DJI', 42010.5, 0.1), row('^VIX', 18.24, 3.1)];

function mount(viewport: Viewport, rows: TapeRow[] = ROWS) {
  const source = signal(rows);
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      { provide: MarketIndexStore, useValue: { rows: source } },
      { provide: ViewportService, useValue: viewportStub(viewport) },
    ],
  });
  const fixture = TestBed.createComponent(BarIndices);
  fixture.detectChanges();
  return { fixture, source, el: fixture.nativeElement as HTMLElement };
}
const texts = (el: HTMLElement, selector: string) => [...el.querySelectorAll(selector)].map((node) => node.textContent!.trim());

describe('sb-bar-indices (v277 §3.1, correction 17)', () => {
  it('declares each index and the width it joins at', () => {
    expect(BAR_INDEX_FLOOR).toEqual({ '^GSPC': 'sm', '^NDX': 'md', '^VIX': 'md' });
  });

  it.each<[Viewport, string[]]>([
    ['xs', []], ['sm', ['S&P 500']], ['md', ['S&P 500', 'Nasdaq 100', 'VIX']],
    ['lg', ['S&P 500', 'Nasdaq 100', 'VIX']], ['xl', ['S&P 500', 'Nasdaq 100', 'VIX']],
  ])('shows at %s: %j, and never the Dow', (viewport, labels) => {
    expect(texts(mount(viewport).el, '.bar-index-label')).toEqual(labels);
  });

  it('reads label, price and signed change, coloured by the printed sign', () => {
    const { el } = mount('lg', [row('^GSPC', 5812.4, 0.42), row('^NDX', 20511.3, -0.31), row('^VIX', 18.24, 0.001)]);
    expect(texts(el, '.bar-index-price')).toEqual([num(5812.4), num(20511.3), num(18.24)]);
    const changes = [...el.querySelectorAll('.bar-index-change')];
    expect(changes.map((node) => node.textContent!.trim())).toEqual([pct(0.42), pct(-0.31), '0.00%']);
    expect(changes.map((node) => [node.classList.contains('up'), node.classList.contains('down')]))
      .toEqual([[true, false], [false, true], [false, false]]);
    for (const node of el.querySelectorAll('.bar-index-price, .bar-index-change')) expect(node.classList).toContain('num');
  });

  it('shows a proxy by its change and the word, never a price, even if the feed sends one (v171 D7)', () => {
    const { el } = mount('lg', [row('^NDX', 480.2, 0.5, { is_proxy: true, proxy_symbol: 'QQQ' })]);
    expect(el.querySelector('.bar-index-price')).toBeNull();
    expect([texts(el, '.bar-index-change'), texts(el, '.bar-index-proxy')]).toEqual([[pct(0.5)], ['proxy']]);
  });

  it('shows a dash for an index with no value, skips one the feed lacks, and draws nothing on an empty feed', () => {
    const { fixture, source, el } = mount('lg', [row('^GSPC', null, null)]);
    expect([texts(el, '.bar-index-label'), texts(el, '.bar-index-change')]).toEqual([['S&P 500'], ['—']]);
    expect(el.querySelector('.bar-index-price, .up, .down')).toBeNull();
    source.set([]);
    fixture.detectChanges();
    expect(el.querySelector('.bar-index')).toBeNull();
  });

  it('is one named group of text: no link, button or tab stop', () => {
    const { el } = mount('lg');
    expect([el.getAttribute('role'), el.getAttribute('aria-label')]).toEqual(['group', 'Market indices']);
    expect(el.querySelector('a, button, [tabindex]')).toBeNull();
  });

  it('keeps the price for a screen reader below 1440 and never wraps', () => {
    const css = componentCss('app/shell/bar-indices.ts');
    const flat = css.replace(/\s+/g, ' ');
    expect(flat).toMatch(/@media \(max-width: 1439px\) \{ \.bar-index-price \{[^}]*clip-path: inset\(50%\);/);
    expect(flat).not.toContain('display: none');
    expect(ruleBody(css, '.bar-index')).toContain('white-space: nowrap;');
  });
});
