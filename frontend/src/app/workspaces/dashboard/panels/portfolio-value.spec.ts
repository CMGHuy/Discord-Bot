import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { describe, expect, it, beforeEach } from 'vitest';

import { EquityCandlesResponse, MarketMeta } from '../../../api/models';
import { EquityCandlesStore } from '../../../stores/equity-candles.store';
import { LiveValuesStore } from '../../../stores/live-values.store';
import { FakeLiveValues } from '../../../testing/fake-live-values';
import { componentCss, ruleBody } from '../../../ui/testing/component-css';
import { equityCandlesStoreStub } from '../../../testing/equity-candles-store.stub';
import { installMatchMediaPolyfill } from '../../../testing/match-media-polyfill';
import { EquityCandles } from './equity-candles';
import { PortfolioValue } from './portfolio-value';

// sb-equity-candles creates a real lightweight-charts chart.
installMatchMediaPolyfill();

const SNAP_META: MarketMeta = {
  as_of: '2026-10-29', refreshing: false, stale_count: 0, missing_count: 0, incomplete: false,
  computed_at: '2026-10-29T14:00:00Z', stale_inputs: false, source: 'snapshot', error: null,
};

const CANDLES: EquityCandlesResponse = {
  tf: '1D', basis: 'mtm', currency_symbol: '€', has_more: false, recording_since: '2026-10-20T13:35:00Z',
  as_of: '2026-10-21T14:35:00Z',
  candles: [{ t: '2026-10-20', o: 100, h: 120, l: 90, c: 110, change: 10, change_pct: 10,
              samples: 4, skipped: 0, approx: false }],
};

describe('portfolio value panel', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        { provide: EquityCandlesStore, useValue: equityCandlesStoreStub(CANDLES) },
        { provide: LiveValuesStore, useClass: FakeLiveValues },
      ],
    });
  });

  function render(inputs: Record<string, unknown>) {
    const f = TestBed.createComponent(PortfolioValue);
    for (const [key, value] of Object.entries(inputs)) f.componentRef.setInput(key, value);
    f.detectChanges();
    return f.nativeElement as HTMLElement;
  }

  it('the sparkline figure carries the snapshot age and the P&L basis', () => {
    const el = render({ balance: 1, changePct: 0.5, currency: '€', meta: SNAP_META });
    expect(el.querySelector('.as-of sb-market-value')).not.toBeNull();
    expect(el.querySelector('.as-of sb-pnl-basis')?.textContent?.trim()).toBe('pre-tax, before modelled frictions');
  });

  it('an empty series still shows the refreshing spinner', () => {
    const el = render({ balance: 1, changePct: null, currency: '€', meta: { ...SNAP_META, computed_at: null, refreshing: true } });
    expect(el.querySelector('.change')).toBeNull();
    expect(el.querySelector('.as-of sb-spinner')).not.toBeNull();
  });

  it('no meta renders no label', () => {
    const el = render({ balance: 1, changePct: 0.5, currency: '€' });
    expect(el.querySelector('.as-of')).toBeNull();
  });

  it('leaves a flat day uncoloured', () => {
    const change = render({ balance: 1, changePct: 0, currency: '€' }).querySelector('.change')!;
    expect(change.classList.contains('pos') || change.classList.contains('neg')).toBe(false);
  });

  it('shows the balance as the hero figure with its currency', () => {
    const el = render({ balance: 997480.01, changePct: 0.36, currency: '€' });
    expect(el.querySelector('.figure')?.textContent).toContain('997,480.01');
    expect(el.querySelector('.figure')?.textContent).toContain('€');
  });

  it('tones the day change by sign', () => {
    expect(render({ balance: 1, changePct: 0.36, currency: '€' })
      .querySelector('.change')?.classList.contains('pos')).toBe(true);
    expect(render({ balance: 1, changePct: -0.36, currency: '€' })
      .querySelector('.change')?.classList.contains('neg')).toBe(true);
  });

  it('renders no value rather than a zero when the balance is missing', () => {
    const el = render({ balance: null, changePct: null, currency: '€' });
    expect(el.querySelector('.figure')?.textContent).not.toContain('0.00');
    expect(el.querySelector('.change')).toBeNull();
  });

  it('draws the equity candles where the sparkline was', () => {
    const el = render({ balance: 1, changePct: 0, points: [1, 2, 3], currency: '€' });
    expect(el.querySelector('sb-equity-candles')).not.toBeNull();
    expect(el.querySelector('sb-sparkline')).toBeNull();
  });

  it('offers the four candle timeframes', () => {
    const el = render({ balance: 1, changePct: 0, currency: '€' });
    const labels = [...el.querySelectorAll('button')].map((b) => b.textContent!.trim());
    expect(labels).toEqual(expect.arrayContaining(['1H', '4H', '1D', '1W']));
    expect(labels).not.toContain('1M');
    expect(labels).not.toContain('ALL');
  });

  it('passes its currency to the candles', () => {
    const el = render({ balance: 1, changePct: 0, currency: '£' });
    expect(el.querySelector('sb-equity-candles .readout')?.textContent).toContain('£');
  });

  it('passes the chart Latest press up to its host', () => {
    const f = TestBed.createComponent(PortfolioValue);
    f.componentRef.setInput('balance', 1);
    f.detectChanges();
    let presses = 0;
    f.componentInstance.viewReset.subscribe(() => (presses += 1));
    f.debugElement.query(By.directive(EquityCandles)).componentInstance.viewReset.emit();
    expect(presses).toBe(1);
  });
});

describe('portfolio figure face (v186 D4)', () => {
  const SOURCE = readFileSync(
    join(process.cwd(), 'src/app/workspaces/dashboard/panels/portfolio-value.ts'),
    'utf8',
  );
  const SOURCE_CSS = componentCss('app/workspaces/dashboard/panels/portfolio-value.ts');

  it('tracks the hero figure like every display figure, keeping its Inter 600 title size', () => {
    const figure = ('\n' + SOURCE_CSS).match(/\n\s*\.figure\s*\{[^}]*\}/)![0];
    expect(figure).toContain('letter-spacing: var(--figure-tracking);');
    expect(figure).toContain('font-weight: 600;');
    expect(figure).toContain('font-size: var(--text-title);');
    expect(figure).toContain('font-variant-numeric: tabular-nums;');
  });

  it('shows the missing-balance dash in a readable colour', () => {
    expect(ruleBody(SOURCE_CSS, '.figure.muted')).toBe('color: var(--text-muted);');
    expect(`${SOURCE}\n${SOURCE_CSS}`).not.toMatch(/color:\s*var\(--text-faint\)/);
  });
});
