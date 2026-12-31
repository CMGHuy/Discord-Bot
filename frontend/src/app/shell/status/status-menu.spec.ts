import { WritableSignal, provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { MarketStatus, TapeRow } from '../../api/models';
import { IntradaySegment, IntradayTrendStore } from '../../stores/intraday-trend.store';
import { LiveValuesStore } from '../../stores/live-values.store';
import { MarketIndexStore } from '../../stores/market-index.store';
import { RegimeBanner, RegimeStore } from '../../stores/regime.store';
import { CLOCK } from '../../ui/clock';
import { num, pct } from '../../ui/format';
import { componentCss, ruleBody } from '../../ui/testing/component-css';
import { KillswitchState, StatusInput, statusEntries } from '../live/live-state';
import { STATUS_MENU_INDICES, StatusMenu, indexAge } from './status-menu';

const NOW = Date.parse('2026-10-29T13:00:00Z');
const ago = (min: number) => new Date(NOW - min * 60_000).toISOString();
const calm: StatusInput = {
  killswitch: 'off', botAlive: true, streamState: 'live', lastSuccess: ago(2), now: NOW, sessionActive: true,
  utilisationPct: 50, shock: null, pricesPaused: false, regime: null, intraday: null, phase: 'regular',
};
const row = (symbol: string, price: number | null, change: number | null, ageS: number | null): TapeRow => ({
  symbol, price, change_pct: change, age_s: ageS, context_kind: null, context_label: null, sort_rank: 2,
});
const BANNER: RegimeBanner = {
  kind: 'reading', tone: 'correction', label: 'Correction · Stress', since: 3, numbers: 'SPX −8.2% from high',
  words: 'Dip in an uptrend.', pullback: false, accessibleName: 'Regime Correction, stress',
};
const SEGMENT: IntradaySegment = { label: 'Down', since: '11:15 ET', tone: 'neg', text: 'Intraday: Down since 11:15 ET', arrow: '↓' };
const status = (phase: MarketStatus['phase']): MarketStatus => ({
  session: 'extended', phase, last_close_at: null, stale_price_s: null, heartbeat: { beat_at: null, cadence_s: 30, stalled: false },
});

let rows: WritableSignal<TapeRow[]>;
let banner: WritableSignal<RegimeBanner | null>;
let segment: WritableSignal<IntradaySegment | null>;
let marketStatus: WritableSignal<MarketStatus | null>;

function mount(change: Partial<StatusInput> = {}, killswitch: KillswitchState = 'off'): ComponentFixture<StatusMenu> {
  const fixture = TestBed.createComponent(StatusMenu);
  fixture.componentRef.setInput('entries', statusEntries({ ...calm, ...change }));
  fixture.componentRef.setInput('killswitch', killswitch);
  fixture.detectChanges();
  return fixture;
}
const host = (fixture: ComponentFixture<StatusMenu>) => fixture.nativeElement as HTMLElement;
const texts = (el: HTMLElement, selector: string) => [...el.querySelectorAll(selector)].map((n) => n.textContent!.replace(/\s+/g, ' ').trim());

describe('StatusMenu (v277 §3.2, corrections 8 and 9)', () => {
  beforeEach(() => {
    rows = signal([row('^GSPC', 5812.4, 0.42, 120), row('^NDX', 20511.3, -0.31, null), row('^DJI', 42011, 0.1, 60), row('^VIX', 18.24, 3.1, 30)]);
    banner = signal(null);
    segment = signal(null);
    marketStatus = signal(status('afterhours'));
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        { provide: CLOCK, useValue: signal(NOW) },
        { provide: MarketIndexStore, useValue: { rows } },
        { provide: RegimeStore, useValue: { banner } },
        { provide: IntradayTrendStore, useValue: { segment } },
        { provide: LiveValuesStore, useValue: { status: marketStatus } },
      ],
    });
  });

  it('opens with the states, then trend, then the indices', () => {
    banner.set(BANNER);
    const el = host(mount({ botAlive: false, regime: BANNER }));
    expect([...el.children].slice(0, 3).map((child) => child.classList[0])).toEqual(['status-states', 'status-trend', 'status-indices']);
  });

  it('lists the states ranked 1-8 worst first, never the phase', () => {
    const el = host(mount({ killswitch: 'engaged', botAlive: false, regime: BANNER }, 'engaged'));
    const states = [...el.querySelectorAll<HTMLElement>('.status-states .status-state')];
    expect(states.map((s) => s.dataset['kind'])).toEqual(['killswitch-engaged', 'bot-down', 'trend']);
    expect(texts(el, '.status-state')).toEqual(['Killswitch engaged', 'Bot down', 'Correction']);
    expect(states.map((s) => s.classList.contains('tone-neg'))).toEqual([true, true, false]);
    expect(states.map((s) => s.querySelector('sb-icon.glyph[name="risk"]') !== null)).toEqual([true, true, false]);
  });

  it('draws no states list when only the phase applies, and no trend without a reading', () => {
    const el = host(mount());
    expect(el.querySelector('.status-states')).toBeNull();
    expect(el.querySelector('.status-trend')).toBeNull();
  });

  it('shows the regime word, its sessions and figures, then the intraday segment', () => {
    banner.set(BANNER);
    segment.set(SEGMENT);
    const el = host(mount());
    expect(texts(el, '.status-trend p')).toEqual(['Trend: Correction · 3 sessions', 'SPX −8.2% from high', 'Dip in an uptrend.', 'Intraday: Down since 11:15 ET']);
    expect(el.querySelector('.trend-numbers')!.classList).toContain('num');
  });

  it('shows the intraday segment alone when the regime is normal', () => {
    segment.set(SEGMENT);
    expect(texts(host(mount()), '.status-trend p')).toEqual(['Intraday: Down since 11:15 ET']);
  });

  it('heads the indices with one market-wide phase line', () => {
    expect(texts(host(mount()), '.status-indices .status-phase')).toEqual(['After hours']);
  });

  it('reads Market open before any market status arrives', () => {
    marketStatus.set(null);
    expect(texts(host(mount()), '.status-phase')).toEqual(['Market open']);
  });

  it('shows S&P 500, Nasdaq 100 and VIX with figure, change and age, never the Dow', () => {
    const el = host(mount());
    const items = [...el.querySelectorAll<HTMLElement>('li.status-index')];
    expect(items.map((li) => li.dataset['symbol'])).toEqual(['^GSPC', '^NDX', '^VIX']);
    expect(texts(el, 'li.status-index .index-label')).toEqual(['S&P 500', 'Nasdaq 100', 'VIX']);
    expect(texts(el, 'li.status-index .index-price')).toEqual([num(5812.4), num(20511.3), num(18.24)]);
    expect(texts(el, 'li.status-index .index-change')).toEqual([pct(0.42), pct(-0.31), pct(3.1)]);
    expect(items.map((li) => li.querySelector('.index-age')?.textContent?.trim() ?? null)).toEqual(['2m ago', null, 'just now']);
    expect(items[0].querySelector('.index-price')!.classList).toContain('num');
  });

  it('skips an index the feed has not priced', () => {
    rows.set([row('^VIX', 18.24, 3.1, 30)]);
    expect(texts(host(mount()), '.index-label')).toEqual(['VIX']);
  });

  it('shows the three indices in a fixed order', () => expect(STATUS_MENU_INDICES).toEqual(['^GSPC', '^NDX', '^VIX']));

  it.each<[number | null | undefined, string | null]>([[null, null], [undefined, null], [30, 'just now'], [300, '5m ago'], [7200, '2h ago']])(
    'indexAge(%s) is %s', (ageS, text) => expect(indexAge(ageS, NOW)).toBe(text));

  it('draws no surface of its own (the popover or drawer does)', () => {
    expect(ruleBody(componentCss('app/shell/status/status-menu.ts'), ':host')).not.toMatch(/background|box-shadow|border:/);
  });
});
