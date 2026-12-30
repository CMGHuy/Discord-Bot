import { provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { beforeEach, describe, expect, it } from 'vitest';

import { LiveAwaiting, LiveEvent } from '../../api/models';
import { LiveStore } from '../../stores/live.store';
import { ATTENTION_STORAGE, AttentionService } from '../../ui/attention/attention.service';
import { LiveAwaitingSection, alertCue, alertedPlanIds, awaitingView, expiryDay } from './live-awaiting-section';
import { componentCss } from '../../ui/testing/component-css';

const NOW = new Date('2026-10-29T13:00:00Z');              // 14:00 Berlin
const ago = (min: number) => new Date(NOW.getTime() - min * 60_000).toISOString();
const awaiting = (over: Partial<LiveAwaiting> = {}): LiveAwaiting => ({
  availability: 'ok', as_of: ago(6), reason: null, count: 3, next_expiry: '2026-10-30T20:00:00+00:00', plan_ids: ['p1', 'p2'], ...over,
});

describe('expiryDay', () => {
  // Merged (v268) from "prints the Berlin calendar day" and "crosses midnight in Berlin, not in UTC".
  it.each([
    { case: 'prints the Berlin calendar day', iso: '2026-10-30T20:00:00+00:00', day: '30 Oct' },
    { case: 'crosses midnight in Berlin, not in UTC', iso: '2026-10-30T23:30:00Z', day: '31 Oct' },
  ])('puts an expiry on its day: $case', ({ iso, day }) => expect(expiryDay(iso)).toBe(day));
  it.each([[null], [''], ['garbage']])('is null for %s', (iso) => expect(expiryDay(iso)).toBeNull());
});

describe('awaitingView (spec v202 §4.2, §6)', () => {
  it('is loading before the first answer, and unavailable when that answer failed', () => {
    expect(awaitingView(null, true, NOW).state).toBe('loading');
    expect(awaitingView(null, false, NOW).state).toBe('unavailable');
  });
  it.each<[Partial<LiveAwaiting>]>([[{ availability: 'unavailable', count: null, reason: 'db down' }], [{ count: null }]])(
    'is unavailable for %o', (change) => expect(awaitingView(awaiting(change), false, NOW).state).toBe('unavailable'));
  it('is empty at zero, and ok above it', () => {
    expect(awaitingView(awaiting({ count: 0, next_expiry: null }), false, NOW).state).toBe('empty');
    expect(awaitingView(awaiting(), false, NOW)).toEqual({
      state: 'ok', count: 3, expiry: '30 Oct', reason: null, asOf: '13:54 · 6m ago', stale: false,
    });
  });
  it('guesses no expiry for bar-count plans', () => expect(awaitingView(awaiting({ next_expiry: null }), false, NOW).expiry).toBeNull());
  it('marks a snapshot older than 900 s as stale', () => {
    expect(awaitingView(awaiting({ as_of: ago(16) }), false, NOW).stale).toBe(true);
    expect(awaitingView(awaiting({ as_of: ago(14) }), false, NOW).stale).toBe(false);
  });
});

describe('LiveAwaitingSection', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), provideRouter([]),
    { provide: LiveStore, useValue: { events: signal<readonly LiveEvent[]>([]) } },
    { provide: ATTENTION_STORAGE, useValue: { getItem: () => '[]', setItem: () => undefined } }] }));

  function mount(value: LiveAwaiting | null, loading = false) {
    const fixture = TestBed.createComponent(LiveAwaitingSection);
    fixture.componentRef.setInput('awaiting', value);
    fixture.componentRef.setInput('loading', loading);
    fixture.componentRef.setInput('now', NOW);
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }
  const text = (node: Element) => node.textContent!.replace(/\s+/g, ' ').trim();

  it('titles the section', () => {
    const section = mount(awaiting()).querySelector('section[aria-labelledby]')!;
    expect(section.querySelector(`#${section.getAttribute('aria-labelledby')}`)!.textContent!.trim()).toBe('Plans awaiting order');
  });

  it('shows the count, the next expiry and a link to the pending plans in the Book', () => {
    const el = mount(awaiting());
    expect(text(el.querySelector('.figure')!)).toBe('3 awaiting order');
    expect(text(el.querySelector('.aside-note')!)).toBe('Next expires 30 Oct');
    const link = el.querySelector<HTMLAnchorElement>('a.link')!;
    expect(link.getAttribute('href')).toBe('/trades?status=PENDING');
    expect(link.textContent!.trim()).toBe('Show in Book ›');
    expect(link.classList).toContain('sb-hit');
    expect(text(el.querySelector('.as-of')!)).toBe('As of 13:54 · 6m ago');
  });

  it('shows zero without a link or an expiry', () => {
    const el = mount(awaiting({ count: 0, next_expiry: null }));
    expect(text(el.querySelector('.figure')!)).toBe('0 awaiting order');
    expect(el.querySelector('a.link')).toBeNull();
    expect(el.querySelector('.aside-note')).toBeNull();
  });

  it('says loading, and says unavailable with the reason', () => {
    expect(text(mount(null, true).querySelector('[role=status]')!)).toBe('Loading…');
    const el = mount(awaiting({ availability: 'unavailable', count: null, reason: 'db down' }));
    expect(text(el.querySelector('.muted')!)).toBe('Plans unavailable · db down');
    expect(el.querySelector('.as-of')).toBeNull();
  });

  it('v277: gives a stale list the warning glyph and words', () => {
    const line = mount(awaiting({ as_of: ago(30) })).querySelector('.as-of')!;
    expect(line.classList).toContain('warn');
    expect(text(line)).toMatch(/^Stale · As of /);
    expect(line.querySelector('sb-icon.glyph')).not.toBeNull();
    expect(componentCss('app/shell/live/live-awaiting-section.ts')).toMatch(/\.as-of\.warn \{\s*color: var\(--warn\);/);
  });

  it('v277: leaves a fresh "As of" plain', () => {
    const line = mount(awaiting()).querySelector('.as-of')!;
    expect(text(line)).toMatch(/^As of /);
    expect(line.querySelector('sb-icon')).toBeNull();
  });
});

const alerted = (ref: string | null, kind: LiveEvent['kind'] = 'plan_alerted'): LiveEvent =>
  ({ at: ago(2), kind, text: 'Alert · AAPL', tone: 'info', ref, pnl: null });

describe('alertedPlanIds (V253-15, Handoff 38)', () => {
  it('lists each alerted plan once and drops the ones that filled or carry no ref', () =>
    expect(alertedPlanIds([alerted('a'), alerted('b'), alerted('a'), alerted('b', 'paper_filled'), alerted(null)]))
      .toEqual(['a']));
});

describe('LiveAwaitingSection attention (V253-15, Handoff 38)', () => {
  let raw: string | null;
  const events = signal<readonly LiveEvent[]>([]);
  function mount(feed: LiveEvent[], value: LiveAwaiting = awaiting(), first = false) {
    raw = first ? null : '[]';
    events.set(feed);
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), provideRouter([]),
      { provide: LiveStore, useValue: { events } },
      { provide: ATTENTION_STORAGE, useValue: { getItem: () => raw, setItem: (_k: string, v: string) => { raw = v; } } }] });
    const fixture = TestBed.createComponent(LiveAwaitingSection);
    fixture.componentRef.setInput('awaiting', value);
    fixture.componentRef.setInput('now', NOW);
    fixture.detectChanges();
    return fixture;
  }
  const figure = (f: ReturnType<typeof mount>) => (f.nativeElement as HTMLElement).querySelector('.figure')!;

  it('puts the New label on the count while an alerted plan is unopened; opening the plan clears it', () => {
    const f = mount([alerted('p1')]);
    expect([...figure(f).classList]).toEqual(expect.arrayContaining(['att', 'att-new', 'att-dot']));
    expect(figure(f).querySelector('.att-chip')!.textContent).toBe('New');
    expect((f.nativeElement as HTMLElement).querySelector('.att-halo')).toBeNull();
    TestBed.inject(AttentionService).markSeen(alertCue('p1'));
    f.detectChanges();
    expect(figure(f).classList).not.toContain('att');
  });

  it.each<[string, LiveEvent[], Partial<LiveAwaiting>]>([
    ['the alert filled', [alerted('p1'), alerted('p1', 'paper_filled')], {}],
    ['the feed is empty', [], {}],
    ['nothing awaits', [alerted('p1')], { count: 0, next_expiry: null }],
    ['the alerted plan is no longer awaiting (cancelled or expired while the count is not zero)', [alerted('gone')], { plan_ids: ['p1', 'p2'] }],
  ])('shows no dot when %s', (_label, feed, change) => {
    expect(figure(mount(feed, awaiting(change))).classList).not.toContain('att');
  });

  it('counts only alerts whose plan is awaiting: a dot for p2 stays while p1 left the awaiting list', () => {
    const f = mount([alerted('p1'), alerted('p2')], awaiting({ plan_ids: ['p2'] }));
    expect(figure(f).classList).toContain('att-new');
    TestBed.inject(AttentionService).markSeen(alertCue('p2'));
    f.detectChanges();
    expect(figure(f).classList).not.toContain('att');
  });

  it('keeps the old behaviour against a payload without plan_ids', () => {
    const f = mount([alerted('p1')], awaiting({ plan_ids: undefined }));
    expect(figure(f).classList).toContain('att-new');
  });

  it('on a first run the alerts already in the feed are history; a later alert is news', () => {
    const f = mount([alerted('p1')], awaiting(), true);
    expect(figure(f).classList).not.toContain('att');
    events.set([alerted('p2'), alerted('p1')]);
    f.detectChanges();
    expect(figure(f).classList).toContain('att-new');
    expect(JSON.parse(raw!)).toEqual(['new:p1']);
  });
});
