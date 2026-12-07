import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { IntradayFlip, IntradaySession, IntradayState } from '../../../api/models';
import { intradayFlip, intradayResponse, utc } from '../../../stores/intraday-trend.fixture';
import { componentCss } from '../../../ui/testing/component-css';
import { IntradayFlips, flipRow, flipsEmptyText } from './intraday-flips';

const SESSION = intradayResponse().session!;
const UP_1030 = intradayFlip({ flipped_at: utc(15, 30), from_state: 'NEUTRAL', to_state: 'UP' });
const DOWN_1115 = intradayFlip();
const UP_1430 = intradayFlip({ flipped_at: utc(19, 30), from_state: 'DOWN', to_state: 'UP' });
const flat = (el: Element | null) => (el?.textContent ?? '').replace(/\s+/g, ' ').trim();

describe('flipRow', () => {
  it('reads the New York time, the new state, its tone and the numbers', () => {
    const row = flipRow(DOWN_1115);
    expect([row.at, row.clock, row.label, row.tone]).toEqual([utc(16, 15), '11:15', 'Down', 'neg']);
    expect(row.detail).toBe('11:15 ET Down: SPY 651.20, VWAP 652.05, EMA 9 651.50 / EMA 21 651.90');
  });

  it('says VWAP n/a when the flip carries none, and greys a Neutral flip', () => {
    const row = flipRow(intradayFlip({ to_state: 'NEUTRAL', vwap: null }));
    expect([row.label, row.tone]).toEqual(['Neutral', 'muted']);
    expect(row.detail).toContain('VWAP n/a');
  });

  it('shows a state name it does not know as given, greyed', () => {
    expect(flipRow(intradayFlip({ to_state: 'UNKNOWN' }))).toMatchObject({ label: 'UNKNOWN', tone: 'muted' });
  });
});

describe('flipsEmptyText', () => {
  it.each([
    ['the store was unreadable', null, 'No data'],
    ['off hours or a non-session day', { state: 'OFF_HOURS', since: null }, 'Market closed'],
    ['the session is open', { state: 'NEUTRAL', since: null }, 'No flips yet today'],
  ] as const)('says the right thing when %s', (_name, state, text) => {
    expect(flipsEmptyText(state as IntradayState | null)).toBe(text);
  });
});

describe('sb-intraday-flips', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  function render(flips: IntradayFlip[], session: IntradaySession | null = SESSION,
                  state: IntradayState | null = { state: 'UP', since: utc(19, 30) }): HTMLElement {
    const fixture = TestBed.createComponent(IntradayFlips);
    fixture.componentRef.setInput('flips', flips);
    fixture.componentRef.setInput('session', session);
    fixture.componentRef.setInput('state', state);
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('lists the flips in time order as a timeline, arrows between them only', () => {
    const el = render([UP_1430, UP_1030, DOWN_1115]);
    expect(el.textContent).toContain("Today's flips");
    const items = [...el.querySelectorAll('ol.timeline > li.flip')];
    expect(items.map((li) => flat(li.querySelector('time')) + ' ' + flat(li.querySelector('.state'))))
      .toEqual(['10:30 Up', '11:15 Down', '14:30 Up']);
    expect(items.map((li) => li.getAttribute('data-tone'))).toEqual(['pos', 'neg', 'pos']);
    expect(el.querySelectorAll('.sep').length).toBe(2);
    expect(items[0].querySelector('.sep')).toBeNull();
    expect(items[1].querySelector('.sep')?.getAttribute('aria-hidden')).toBe('true');
    expect(items[1].querySelector('time')?.getAttribute('datetime')).toBe(utc(16, 15));
    expect(items[1].getAttribute('title')).toContain('SPY 651.20');
  });

  it('says "No flips yet today" during the session', () => {
    const el = render([], SESSION, { state: 'NEUTRAL', since: null });
    expect(el.querySelector('ol.timeline')).toBeNull();
    expect(flat(el.querySelector('.empty'))).toBe('No flips yet today');
  });

  it('says "Market closed" off hours and on a non-session day', () => {
    expect(flat(render([], SESSION, { state: 'OFF_HOURS', since: null }).querySelector('.empty'))).toBe('Market closed');
    expect(flat(render([], null, { state: 'OFF_HOURS', since: null }).querySelector('.empty'))).toBe('Market closed');
  });

  it('still lists the day after the close', () => {
    const el = render([UP_1030, DOWN_1115], SESSION, { state: 'OFF_HOURS', since: null });
    expect(el.querySelectorAll('li.flip').length).toBe(2);
    expect(el.querySelector('.empty')).toBeNull();
  });

  it('notes an early close at 13:00 ET, and nothing on a normal day', () => {
    const early = { ...SESSION, close: utc(18, 0), early_close: true };
    expect(flat(render([UP_1030], early).querySelector('.note'))).toBe('Early close: the session ends at 13:00 ET.');
    expect(render([UP_1030]).querySelector('.note')).toBeNull();
  });

  it('stacks the flips without arrows on a phone and wraps them on one line wider', () => {
    const css = componentCss('app/workspaces/dashboard/panels/intraday-flips.ts');
    expect(css).toMatch(/\.timeline \{[^}]*flex-wrap: wrap;/);
    expect(css).toMatch(/@media \(max-width: 639px\) \{[^@]*\.timeline \{[^}]*flex-direction: column;/);
    expect(css).toMatch(/@media \(max-width: 639px\) \{[^@]*\.sep \{\s*display: none;\s*\}/);
  });
});
