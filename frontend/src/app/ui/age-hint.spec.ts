import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { ConnectionStore } from '../stores/connection.store';
import { MarketPhase, MarketStatus, TradeRow } from '../api/models';
import { AgeHint, PAGE_PRICE_WINDOW_S, ageText, marketAgeLabel } from './age-hint';
import { stalePrice } from './attention/attention';

let marketActive: boolean | null = true;

function render(ageS: number | null, windowS = PAGE_PRICE_WINDOW_S): HTMLElement {
  const f = TestBed.createComponent(AgeHint);
  f.componentRef.setInput('ageS', ageS);
  f.componentRef.setInput('windowS', windowS);
  f.detectChanges();
  return f.nativeElement as HTMLElement;
}

describe('ageText (v171 D2)', () => {
  // Merged (v268) from "reads seconds under a minute", "rounds seconds" and
  // "reads hours past an hour".
  it.each([
    { case: 'seconds under a minute', ageS: 12, expected: '12 s ago' },
    { case: 'rounded seconds', ageS: 12.6, expected: '13 s ago' },
    { case: 'hours past an hour', ageS: 7300, expected: '2 h ago' },
  ])('reads $case', ({ ageS, expected }) => expect(ageText(ageS)).toBe(expected));
  it('reads whole minutes', () => {
    expect(ageText(60)).toBe('1 min ago');
    expect(ageText(119)).toBe('1 min ago');
    expect(ageText(180)).toBe('3 min ago');
  });
  it('reads whole days from 24 h on (v248)', () => {
    expect(ageText(86_399)).toBe('23 h ago');
    expect(ageText(86_400)).toBe('1 d ago');
    expect(ageText(2 * 86_400 + 7_200)).toBe('2 d ago');
  });
  it('is null for no age, NaN or a negative age', () => {
    expect(ageText(null)).toBeNull();
    expect(ageText(Number.NaN)).toBeNull();
    expect(ageText(-1)).toBeNull();
  });
});

describe('AgeHint (sb-age-hint)', () => {
  beforeEach(() => {
    marketActive = true;
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(),
      { provide: ConnectionStore, useValue: { marketActive: () => marketActive } }] });
  });

  it('renders nothing while the market is closed or its state is unknown, however old', () => {
    marketActive = false;
    expect(render(7200).querySelector('.age-hint')).toBeNull();
    marketActive = null;
    expect(render(7200).querySelector('.age-hint')).toBeNull();
  });

  it('renders nothing inside the window', () => {
    expect(render(60).querySelector('.age-hint')).toBeNull();
    expect(render(14, 15).querySelector('.age-hint')).toBeNull();
  });

  it('renders the age once the price is older than its window', () => {
    expect(render(61).querySelector('.age-hint')?.textContent?.trim()).toBe('1 min ago');
    expect(render(16, 15).querySelector('.age-hint')?.textContent?.trim()).toBe('16 s ago');
  });

  it('renders nothing for an unknown age (pre-v171 rows, flag off)', () => {
    expect(render(null).querySelector('.age-hint')).toBeNull();
  });

  it('is plain text: no spinner, no icon, never the word live', () => {
    const el = render(240);
    expect(el.querySelector('svg, .spinner, sb-icon')).toBeNull();
    expect(el.textContent?.toLowerCase()).not.toContain('live');
    expect(el.querySelector('.age-hint')?.getAttribute('title')).toBe('Price is 4 min old');
  });
});

const NOW = Date.parse('2026-10-31T15:00:00Z'); // a Saturday

describe('marketAgeLabel (v201)', () => {
  const st = (session: MarketStatus['session'], stalled = false): MarketStatus => ({
    session, last_close_at: '2026-10-30T20:00:00Z', stale_price_s: 120,
    heartbeat: { beat_at: null, cadence_s: 30, stalled },
  });

  it('fresh price in regular hours reads its age', () =>
    expect(marketAgeLabel(new Date(NOW - 12_000).toISOString(), NOW, st('regular'))).toEqual({ text: '12 s ago', tone: 'fresh' }));
  it('a price at or past the regular limit is old, in words (v277 correction 4)', () => {
    expect(marketAgeLabel(new Date(NOW - 180_000).toISOString(), NOW, st('regular'))).toEqual({ text: 'Old price, 3m', tone: 'stale' });
    expect(marketAgeLabel(new Date(NOW - 120_000).toISOString(), NOW, st('regular')).tone).toBe('stale');
    expect(marketAgeLabel(new Date(NOW - 119_000).toISOString(), NOW, st('regular')).tone).toBe('fresh');
  });
  it('the server flag makes a fresh age old (v277 correction 4)', () =>
    expect(marketAgeLabel(new Date(NOW - 12_000).toISOString(), NOW, st('regular'), { priceStale: true }))
      .toEqual({ text: 'Old price, 12s', tone: 'stale' }));
  it('agrees with the row cue on every age around the limit (v277 correction 4)', () => {
    for (const s of [119, 120, 121, 900]) {
      const asOf = new Date(NOW - s * 1000).toISOString();
      const cue = stalePrice({ price_as_of: asOf, current_price_stale: false } as TradeRow, st('regular'), NOW, 15);
      expect(marketAgeLabel(asOf, NOW, st('regular')).tone === 'stale').toBe(cue);
    }
  });
  // Merged (v268) from "closed market reads "market closed · last trade <age>", grey (v248)",
  // "closed market counts days for an older price (v248)", "no as-of outside the session
  // gives no text (v248)", "pre-market reads its last trade in grey, never stale (v248)",
  // "after hours reads its last trade in grey (v248)", "a holiday is whatever the server
  // calls it: closed on a weekday morning (v248)" and "a half-day afternoon follows the
  // server: extended reads after hours, not stale (v248)".
  it.each<{ case: string; asOf: string | null; now: number; session: MarketStatus['session']; text: string | null }>([
    { case: 'market closed with the last trade age, grey (v248)', asOf: '2026-10-30T19:59:58Z', now: NOW, session: 'closed', text: 'market closed · last trade 19 h ago' },
    { case: 'market closed counting days for an older price (v248)', asOf: '2026-10-28T19:40:00Z', now: NOW, session: 'closed', text: 'market closed · last trade 2 d ago' },
    { case: 'no text with no as-of outside the session (v248)', asOf: null, now: NOW, session: 'extended', text: null },
    { case: 'pre-market with its last trade in grey, never stale (v248)', asOf: '2026-10-29T20:00:00Z', now: Date.parse('2026-10-30T12:00:00Z'), session: 'extended', text: 'pre-market · last trade 16 h ago' },
    { case: 'after hours with its last trade in grey (v248)', asOf: '2026-10-30T20:00:00Z', now: Date.parse('2026-10-30T21:30:00Z'), session: 'extended', text: 'after hours · last trade 1 h ago' },
    { case: 'a holiday as the server calls it: closed on a weekday morning (v248)', asOf: '2026-11-25T21:00:00Z', now: Date.parse('2026-11-26T16:00:00Z'), session: 'closed', text: 'market closed · last trade 19 h ago' },
    { case: 'a half-day afternoon: extended reads after hours, not stale (v248)', asOf: '2026-11-27T18:00:00Z', now: Date.parse('2026-11-27T19:00:00Z'), session: 'extended', text: 'after hours · last trade 1 h ago' },
  ])('labels an off-session price: $case', ({ asOf, now, session, text }) =>
    expect(marketAgeLabel(asOf, now, st(session))).toEqual({ text, tone: 'closed' }));
  it('stalled feed wins over extended (v248)', () =>
    expect(marketAgeLabel('2026-10-29T20:00:00Z', Date.parse('2026-10-30T12:00:00Z'), st('extended', true)).tone)
      .toBe('stalled'));
  it('stalled feed wins over closed', () =>
    expect(marketAgeLabel('2026-10-30T19:59:58Z', NOW, st('closed', true)).tone).toBe('stalled'));
  it('no as-of gives no text', () => expect(marketAgeLabel(null, NOW, st('regular')).text).toBeNull());
  it('no status yet reads the age, fresh', () =>
    expect(marketAgeLabel(new Date(NOW - 5_000).toISOString(), NOW, null)).toEqual({ text: '5 s ago', tone: 'fresh' }));
});

describe('marketAgeLabel snapshot', () => {
  const status = (session: MarketStatus['session'], stalled = false): MarketStatus => ({
    session, last_close_at: '2026-10-30T20:00:00Z', stale_price_s: 120, stale_snapshot_s: 600,
    heartbeat: { beat_at: null, cadence_s: 30, stalled },
  });
  const ago = (s: number) => new Date(NOW - s * 1000).toISOString();
  const snap = (computedAt: string | null, staleInputs = false) =>
    ({ kind: 'snapshot' as const, computedAt, staleInputs });

  it('takes snapshot age from computed_at, regardless of the input date', () =>
    expect(marketAgeLabel('2026-10-28', NOW, status('regular'), snap(ago(180))))
      .toEqual({ text: '3 min ago', tone: 'fresh' }));
  it('uses the snapshot age limit', () =>
    expect(marketAgeLabel(null, NOW, status('regular'), snap(ago(700))).tone).toBe('stale'));
  it('flags stale inputs even for a recent snapshot', () =>
    expect(marketAgeLabel(null, NOW, status('extended'), snap(ago(5), true)).tone).toBe('stale'));
  it('flags stale inputs even when built after the close', () =>
    expect(marketAgeLabel(null, NOW, status('closed'), snap('2026-10-30T21:10:00Z', true)).tone).toBe('stale'));
  // Merged (v268) from "shows the last close when built after the close", "shows its own
  // time as stale when built before the close" and "shows no age when computed_at is null".
  it.each<{ case: string; asOf: string | null; session: MarketStatus['session']; computedAt: string | null; expected: { text: string | null; tone: string } }>([
    { case: 'the last close when built after the close', asOf: null, session: 'closed', computedAt: '2026-10-30T21:10:00Z', expected: { text: 'as of last close · Fri 16:00 ET', tone: 'closed' } },
    { case: 'its own time as stale when built before the close', asOf: null, session: 'closed', computedAt: '2026-10-30T19:00:00Z', expected: { text: 'as of Fri 15:00 ET', tone: 'stale' } },
    { case: 'no age when computed_at is null', asOf: '2026-10-28', session: 'regular', computedAt: null, expected: { text: null, tone: 'fresh' } },
  ])('shows $case', ({ asOf, session, computedAt, expected }) =>
    expect(marketAgeLabel(asOf, NOW, status(session), snap(computedAt))).toEqual(expected));
  it('gives a stalled heartbeat priority over stale inputs', () =>
    expect(marketAgeLabel(null, NOW, status('regular', true), snap(ago(5), true)).tone).toBe('stalled'));
});

// v266: the server's six-phase clock names the night. 2026-12-08 is a Tuesday (EST, UTC-5).
const TUE_0200_ET = Date.parse('2026-12-08T07:00:00Z');   // overnight session
const MON_2030_ET = Date.parse('2026-12-08T01:30:00Z');   // maintenance pause

describe('marketAgeLabel by phase (v266)', () => {
  const st = (session: MarketStatus['session'], phase?: MarketPhase, stalled = false): MarketStatus => ({
    session, phase, last_close_at: '2026-12-07T21:00:00Z', stale_price_s: 900,
    heartbeat: { beat_at: null, cadence_s: 300, stalled },
  });

  it('the overnight session reads "overnight", grey, while the price is fresh', () =>
    expect(marketAgeLabel('2026-12-08T06:55:00Z', TUE_0200_ET, st('closed', 'overnight')))
      .toEqual({ text: 'overnight · last trade 5 min ago', tone: 'closed' }));
  it('the 20:00-21:00 pause reads "market pause", grey', () =>
    expect(marketAgeLabel('2026-12-08T01:00:00Z', MON_2030_ET, st('closed', 'pause')))
      .toEqual({ text: 'market pause · last trade 30 min ago', tone: 'closed' }));
  it('a closed phase reads "market closed"', () =>
    expect(marketAgeLabel('2026-10-30T19:59:58Z', NOW, st('closed', 'closed')))
      .toEqual({ text: 'market closed · last trade 19 h ago', tone: 'closed' }));
  it('pre-market comes from the phase, not the New York hour', () =>
    // 21:30 UTC = 17:30 ET: the hour guess would say after hours.
    expect(marketAgeLabel('2026-10-30T21:25:00Z', Date.parse('2026-10-30T21:30:00Z'), st('extended', 'premarket')).text)
      .toBe('pre-market · last trade 5 min ago'));
  it('after hours comes from the phase, not the New York hour', () =>
    // 12:00 UTC = 08:00 ET: the hour guess would say pre-market.
    expect(marketAgeLabel('2026-10-30T11:55:00Z', Date.parse('2026-10-30T12:00:00Z'), st('extended', 'afterhours')).text)
      .toBe('after hours · last trade 5 min ago'));
  it('without a phase (older server) the v248 rule still decides', () => {
    expect(marketAgeLabel('2026-10-29T20:00:00Z', Date.parse('2026-10-30T12:00:00Z'), st('extended')).text)
      .toBe('pre-market · last trade 16 h ago');
    expect(marketAgeLabel('2026-12-08T06:30:00Z', TUE_0200_ET, st('closed')).text)
      .toBe('market closed · last trade 30 min ago');
  });
  it('an unknown phase from a newer server falls back to the three-state rule', () =>
    expect(marketAgeLabel('2026-12-08T06:30:00Z', TUE_0200_ET,
      st('closed', 'lunch' as unknown as MarketPhase)).text).toBe('market closed · last trade 30 min ago'));
  it('a regular phase keeps the fresh/stale reading', () => {
    expect(marketAgeLabel(new Date(NOW - 12_000).toISOString(), NOW, st('regular', 'regular')))
      .toEqual({ text: '12 s ago', tone: 'fresh' });
    expect(marketAgeLabel(new Date(NOW - 1_000_000).toISOString(), NOW, st('regular', 'regular')).tone).toBe('stale');
  });
  it('a stalled feed wins over the overnight label', () =>
    expect(marketAgeLabel('2026-12-08T06:30:00Z', TUE_0200_ET, st('closed', 'overnight', true)))
      .toEqual({ text: '30 min ago', tone: 'stalled' }));
  it('no as-of overnight gives no text', () =>
    expect(marketAgeLabel(null, TUE_0200_ET, st('closed', 'overnight'))).toEqual({ text: null, tone: 'closed' }));
  it('no night label is longer than today\'s "market closed", so it fits where that fits', () => {
    const prefix = (phase: MarketPhase) =>
      marketAgeLabel('2026-12-08T06:55:00Z', TUE_0200_ET, st('closed', phase)).text!.split(' · ')[0];
    for (const phase of ['overnight', 'pause', 'premarket', 'afterhours'] as const) {
      expect(prefix(phase).length).toBeLessThanOrEqual('market closed'.length);
    }
  });
  it.each<{ phase: MarketPhase; session: MarketStatus['session'] }>([
    { phase: 'overnight', session: 'closed' },
    { phase: 'premarket', session: 'extended' },
    { phase: 'afterhours', session: 'extended' },
    { phase: 'regular', session: 'regular' },
  ])('an old price in the $phase session reads "Old price" with the warning tone (v277 correction 4)', ({ phase, session }) =>
    expect(marketAgeLabel('2026-12-08T06:30:00Z', TUE_0200_ET, st(session, phase)))
      .toEqual({ text: 'Old price, 30m', tone: 'stale' }));
  it('a closed market or the pause keeps "last trade" at any age (v277 correction 4)', () => {
    expect(marketAgeLabel('2026-12-08T01:00:00Z', MON_2030_ET, st('closed', 'pause'), { priceStale: true }))
      .toEqual({ text: 'market pause · last trade 30 min ago', tone: 'closed' });
    expect(marketAgeLabel('2026-12-08T06:30:00Z', TUE_0200_ET, st('closed', 'closed')))
      .toEqual({ text: 'market closed · last trade 30 min ago', tone: 'closed' });
  });
  it('old is decided at exactly the limit (>=), as the row cue decides it', () =>
    expect(marketAgeLabel('2026-12-08T06:45:00Z', TUE_0200_ET, st('closed', 'overnight')).tone).toBe('stale'));
});

describe('marketAgeLabel snapshot by phase (v266)', () => {
  const status = (session: MarketStatus['session'], phase?: MarketPhase): MarketStatus => ({
    session, phase, last_close_at: '2026-10-30T20:00:00Z', stale_price_s: 900, stale_snapshot_s: 1800,
    heartbeat: { beat_at: null, cadence_s: 300, stalled: false },
  });
  const ago = (s: number) => new Date(NOW - s * 1000).toISOString();
  const snap = (computedAt: string | null) => ({ kind: 'snapshot' as const, computedAt, staleInputs: false });

  it('overnight judges a snapshot on its age, not "as of last close"', () => {
    expect(marketAgeLabel(null, NOW, status('closed', 'overnight'), snap(ago(300))))
      .toEqual({ text: '5 min ago', tone: 'fresh' });
    expect(marketAgeLabel(null, NOW, status('closed', 'overnight'), snap(ago(2000))).tone).toBe('stale');
  });
  it('the pause reads "as of last close" like closed', () =>
    expect(marketAgeLabel(null, NOW, status('closed', 'pause'), snap('2026-10-30T21:10:00Z')))
      .toEqual({ text: 'as of last close · Fri 16:00 ET', tone: 'closed' }));
  it('a closed phase reads "as of last close"', () =>
    expect(marketAgeLabel(null, NOW, status('closed', 'closed'), snap('2026-10-30T21:10:00Z')))
      .toEqual({ text: 'as of last close · Fri 16:00 ET', tone: 'closed' }));
  it('without a phase the three-state closed rule holds', () =>
    expect(marketAgeLabel(null, NOW, status('closed'), snap('2026-10-30T21:10:00Z')))
      .toEqual({ text: 'as of last close · Fri 16:00 ET', tone: 'closed' }));
  it('premarket by phase is judged on age, as extended was', () =>
    expect(marketAgeLabel(null, NOW, status('extended', 'premarket'), snap(ago(60))))
      .toEqual({ text: '1 min ago', tone: 'fresh' }));
});
