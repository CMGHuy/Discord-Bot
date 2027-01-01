import { provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { MarketStatus, TapeRow } from '../api/models';
import { LiveValuesStore } from '../stores/live-values.store';
import { MarketIndexStore } from '../stores/market-index.store';
import { Viewport, ViewportService } from '../ui/breakpoints';
import { num, pct } from '../ui/format';
import { componentCss, ruleBody } from '../ui/testing/component-css';
import { viewportStub } from '../ui/testing/viewport-stub';
import { BAR_INDEX_FLOOR, BarIndices } from './bar-indices';

const row = (symbol: string, price: number | null, change_pct: number | null, extra: Partial<TapeRow> = {}) =>
  ({ symbol, price, change_pct, context_kind: null, context_label: null, sort_rank: 2, ...extra }) as TapeRow;
const ROWS = [row('^GSPC', 5812.4, 0.42), row('^NDX', 20511.3, -0.31), row('^DJI', 42010.5, 0.1), row('^VIX', 18.24, 3.1)];

const status = (session: MarketStatus['session'], phase?: MarketStatus['phase']): MarketStatus => ({
  session, phase, last_close_at: null, stale_price_s: null, heartbeat: { beat_at: null, cadence_s: 30, stalled: false },
});

function mount(viewport: Viewport, rows: TapeRow[] = ROWS) {
  const source = signal(rows);
  const market = signal<MarketStatus | null>(null);
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      { provide: LiveValuesStore, useValue: { status: market } },
      { provide: MarketIndexStore, useValue: { rows: source } },
      { provide: ViewportService, useValue: viewportStub(viewport) },
    ],
  });
  const fixture = TestBed.createComponent(BarIndices);
  fixture.detectChanges();
  return { fixture, source, market, el: fixture.nativeElement as HTMLElement };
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

  it.each<[MarketStatus['session'], MarketStatus['phase']]>([['closed', 'closed'], ['closed', 'pause'], ['closed', undefined]])(
    'says the figures are the last ones while the market is closed (%s, %s)', (session, phase) => {
      const { fixture, market, el } = mount('lg');
      market.set(status(session, phase));
      fixture.detectChanges();
      expect(el.classList).toContain('closed');
      expect(el.getAttribute('title')).toBe('Market closed: last values');
      expect(el.getAttribute('aria-label')).toBe('Market indices, market closed: last values');
      expect(el.textContent).not.toContain('closed');          // the bar gets no wider
    });

  it.each<MarketStatus | null>([null, status('regular', 'regular'), status('extended', 'premarket')])(
    'marks nothing while the market is not known to be closed (%o)', (value) => {
      const { fixture, market, el } = mount('lg');
      market.set(value);
      fixture.detectChanges();
      expect([el.classList.contains('closed'), el.getAttribute('title'), el.getAttribute('aria-label')])
        .toEqual([false, null, 'Market indices']);
    });

  it('mutes every figure while closed, the direction colours included', () => {
    const css = componentCss('app/shell/bar-indices.ts');
    expect(css.replace(/\s+/g, ' ')).toMatch(/:host\(\.closed\) \.bar-index-price, :host\(\.closed\) \.bar-index-change[^{]*\{ color: var\(--text-muted\); \}/);
  });

  it('keeps the price for a screen reader below 1440 and never wraps', () => {
    const css = componentCss('app/shell/bar-indices.ts');
    const flat = css.replace(/\s+/g, ' ');
    expect(flat).toMatch(/@media \(max-width: 1439px\) \{ \.bar-index-price \{[^}]*clip-path: inset\(50%\);/);
    expect(flat).not.toContain('display: none');
    expect(ruleBody(css, '.bar-index')).toContain('white-space: nowrap;');
  });
});
