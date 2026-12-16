import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { MarketStatus } from '../../api/models';
import { staleChip } from '../attention/attention';
import { provideMotion } from '../motion/motion.service';
import { componentCss } from '../testing/component-css';
import { LivePill, LivePillInput, LivePillState, livePill, nextTick, quoteAgeS } from './live-pill';

const status = (session: MarketStatus['session'], stale: number | null = 120): MarketStatus => ({
  session, last_close_at: null, stale_price_s: stale, heartbeat: { beat_at: null, cadence_s: 15, stalled: false },
});
const pill = (o: Partial<LivePillInput> = {}) =>
  livePill({ price: 151.02, prior: 150, ageS: 10, status: status('regular'), windowS: 60, ...o });

describe('livePill (v255 §4)', () => {
  it('points up or down against the previous tick, and nowhere on the first or an equal one', () => {
    expect(pill()).toEqual({ text: '151.02', arrow: 'up', state: 'live', chip: null });
    expect(pill({ prior: 152 })?.arrow).toBe('down');
    expect(pill({ prior: null })?.arrow).toBeNull();
    expect(pill({ prior: 151.02 })?.arrow).toBeNull();
  });

  it('is no pill without a finite price', () => {
    expect([pill({ price: null }), pill({ price: Number.NaN }), pill({ price: Infinity })]).toEqual([null, null, null]);
  });

  it('goes stale at the server threshold, inclusive, in the regular session only', () => {
    expect(pill({ ageS: 119 })).toMatchObject({ state: 'live', chip: null });
    expect(pill({ ageS: 120 })).toMatchObject({ state: 'stale', chip: 'STALE 2m' });
    expect(pill({ ageS: 185 })).toMatchObject({ state: 'stale', chip: 'STALE 3m' });
    expect(pill({ ageS: 9000, status: null })).toMatchObject({ state: 'live', chip: null });
  });

  it('falls back to twice the page window when the server sends no threshold', () => {
    expect(pill({ ageS: 119, status: status('regular', null) })?.state).toBe('live');
    expect(pill({ ageS: 120, status: status('regular', null) })?.state).toBe('stale');
  });

  it('is never stale without an age', () => {
    expect(pill({ ageS: null })?.state).toBe('live');
  });

  it('says CLOSED out of session, extended hours and an old price included', () => {
    for (const session of ['closed', 'extended'] as const) {
      expect(pill({ ageS: 9000, status: status(session) })).toMatchObject({ state: 'closed', chip: 'CLOSED' });
    }
  });

  it('stays on the session whatever the v266 phase says, so overnight is still CLOSED here (v267)', () => {
    const overnight: MarketStatus = { ...status('closed'), phase: 'overnight' };
    expect(pill({ ageS: 9000, status: overnight })).toMatchObject({ state: 'closed', chip: 'CLOSED' });
  });
});

describe('nextTick and quoteAgeS', () => {
  const at = (price: number | null, ticker: string | null = 'AAPL') => ({ ticker, price });

  it('remembers the previous different price of the same ticker', () => {
    const first = nextTick(at(150), undefined);
    const second = nextTick(at(151), first);
    expect([first.prior, second.prior]).toEqual([null, 150]);
    expect(nextTick(at(151), second)).toBe(second);
  });

  it('keeps the last tick through a missing price and starts over for another ticker', () => {
    const tick = nextTick(at(151), nextTick(at(150), undefined));
    expect(nextTick(at(null), tick)).toBe(tick);
    expect(nextTick(at(90, 'MSFT'), tick)).toEqual({ ticker: 'MSFT', price: 90, prior: null });
    expect(nextTick(at(null, null), tick)).toEqual({ ticker: null, price: null, prior: null });
  });

  it('has no arrow memory when the first price arrives after none', () => {
    expect(nextTick(at(150), nextTick(at(null), undefined)).prior).toBeNull();
  });

  it('ages a quote, never below zero, and reads a missing or broken time as no age', () => {
    const now = Date.parse('2026-11-30T15:03:00Z');
    expect(quoteAgeS('2026-11-30T15:00:00Z', now)).toBe(180);
    expect(quoteAgeS('2026-11-30T15:04:00Z', now)).toBe(0);
    expect([quoteAgeS(null, now), quoteAgeS('nonsense', now)]).toEqual([null, null]);
  });
});

describe('staleChip (exported from v253 attention)', () => {
  it('reads seconds, minutes and hours', () => {
    expect([staleChip(null), staleChip(59), staleChip(60), staleChip(3599), staleChip(3600)])
      .toEqual(['STALE', 'STALE 59s', 'STALE 1m', 'STALE 59m', 'STALE 1h']);
  });
});

describe('sb-live-pill', () => {
  const LIVE: LivePillState = { text: '151.02', arrow: 'up', state: 'live', chip: null };

  function mount(state: LivePillState = LIVE, animate = true) {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), provideMotion(animate)] });
    const fixture = TestBed.createComponent(LivePill);
    fixture.componentRef.setInput('state', state);
    fixture.componentRef.setInput('price', 151.02);
    fixture.componentRef.setInput('y', 40);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const tick = (price: number) => {
      fixture.componentRef.setInput('price', price);
      fixture.detectChanges();
    };
    return { el, tick, value: () => el.querySelector('.value') as HTMLElement };
  }

  it('reads price and arrow, sits at y and names itself', () => {
    const { el, value } = mount();
    expect(value().textContent?.trim()).toBe('151.02');
    expect(value().querySelector('sb-icon')).not.toBeNull();
    expect(el.style.top).toBe('40px');
    expect(el.querySelector('.chip')).toBeNull();
    expect(el.getAttribute('aria-label')).toBe('Live price 151.02, up');
  });

  it('shows no arrow on a first price, and its chip by state', () => {
    const { el, value } = mount({ text: '151.02', arrow: null, state: 'stale', chip: 'STALE 3m' });
    expect(value().textContent?.trim()).toBe('151.02');
    expect(el.querySelector('.chip')?.textContent).toBe('STALE 3m');
    expect(el.dataset['state']).toBe('stale');
    expect(el.getAttribute('aria-label')).toBe('Live price 151.02, STALE 3m');
  });

  it('names a falling price down and a closed market CLOSED', () => {
    const { el } = mount({ text: '9.50', arrow: 'down', state: 'closed', chip: 'CLOSED' });
    expect(el.getAttribute('aria-label')).toBe('Live price 9.50, down, CLOSED');
  });

  it.each([true, false])('flashes the text, not the pill, on a tick (animate %s: colour stays under reduced motion)', (animate) => {
    const { el, tick, value } = mount(LIVE, animate);
    expect(value().className).not.toContain('flash');
    tick(152);
    expect(value().classList).toContain('flash-up');
    tick(150);
    expect(value().classList).toContain('flash-down');
    expect(el.className).not.toContain('flash');
  });

  it('never takes a pointer, is opaque, and paints stale in the warn colour', () => {
    const css = componentCss('app/ui/chart/live-pill.ts');
    expect(css).toContain('pointer-events: none;');
    expect(css).toContain('background: var(--surface-raised);');
    expect(css).toMatch(/data-state=["']?stale["']?[^{]*\{[^}]*var\(--warn\)/);
  });
});
