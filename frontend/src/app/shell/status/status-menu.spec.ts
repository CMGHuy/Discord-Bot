import { WritableSignal, provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { LiveAwaiting, LiveHeat, MarketStatus, TapeRow } from '../../api/models';
import { ConnectionStore } from '../../stores/connection.store';
import { IntradaySegment, IntradayTrendStore } from '../../stores/intraday-trend.store';
import { LiveStore } from '../../stores/live.store';
import { SessionStore } from '../../stores/session.store';
import { VoiceSpeaker, VoiceState } from '../../voice/voice-speaker';
import { LiveValuesStore } from '../../stores/live-values.store';
import { MarketIndexStore } from '../../stores/market-index.store';
import { RegimeBanner, RegimeStore } from '../../stores/regime.store';
import { CLOCK } from '../../ui/clock';
import { num, pct } from '../../ui/format';
import { componentCss, ruleBody } from '../../ui/testing/component-css';
import { KillswitchState, StatusInput, heatStripText, liveTime, statusEntries } from '../live/live-state';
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
  kind: 'reading', label: 'Correction · Stress', since: 3, numbers: 'SPX −8.2% from high',
  words: 'Dip in an uptrend.',
};
const SEGMENT: IntradaySegment = { label: 'Down', since: '11:15 ET', text: 'Intraday: Down since 11:15 ET' };
const HEAT: LiveHeat = {
  availability: 'ok', as_of: ago(0), reason: null, open_pct: 4.2, cap_pct: 6, utilisation_pct: 70, open_amount: 2010.4,
  cap_amount: 2893, headroom_pct: 1.8, headroom_amount: 883, balance: 48210, includes_resting: true,
};
const AWAITING: LiveAwaiting = { availability: 'ok', as_of: ago(0), reason: null, count: 3, next_expiry: null };
const status = (phase: MarketStatus['phase']): MarketStatus => ({
  session: 'extended', phase, last_close_at: null, stale_price_s: null, heartbeat: { beat_at: null, cadence_s: 30, stalled: false },
});

let rows: WritableSignal<TapeRow[]>;
let banner: WritableSignal<RegimeBanner | null>;
let segment: WritableSignal<IntradaySegment | null>;
let marketStatus: WritableSignal<MarketStatus | null>;
let isAdmin: WritableSignal<boolean>;
let voice: WritableSignal<VoiceState>;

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
    isAdmin = signal(true);
    voice = signal('live');
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([]),
        { provide: CLOCK, useValue: signal(NOW) },
        { provide: MarketIndexStore, useValue: { rows } },
        { provide: RegimeStore, useValue: { banner } },
        { provide: IntradayTrendStore, useValue: { segment } },
        { provide: LiveValuesStore, useValue: { status: marketStatus } },
        { provide: ConnectionStore, useValue: { botLastSuccess: signal(ago(6)), currency: signal('$') } },
        { provide: LiveStore, useValue: { heat: signal(HEAT), awaiting: signal(AWAITING) } },
        { provide: SessionStore, useValue: { isAdmin } },
        { provide: VoiceSpeaker, useValue: { state: voice, busy: signal(false), unlock: vi.fn(), mute: vi.fn(), rearm: vi.fn() } },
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
    expect(texts(el, '.status-state')).toEqual(['Killswitch engaged', 'Bot down', 'Correction · Stress']);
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
    expect(texts(el, '.status-trend p')).toEqual(['Trend: Correction · Stress · 3 sessions', 'SPX −8.2% from high', 'Dip in an uptrend.', 'Intraday: Down since 11:15 ET']);
    expect(el.querySelector('.trend-numbers')!.classList).toContain('num');
  });

  it('words an unread trend as such, in the trend section and not among the states', () => {
    const none: RegimeBanner = { kind: 'none', label: 'No reading', since: null, numbers: null, words: null };
    banner.set(none);
    const el = host(mount({ regime: none }));
    expect(texts(el, '.trend-lead')).toEqual(['Trend: no reading']);
    expect(el.querySelector('.status-states')).toBeNull();
  });

  it('claims no killswitch state before the first answer', () => {
    expect(texts(host(mount({}, 'pending')), 'a[data-row="killswitch"]')).toEqual(['Killswitch not read yet']);
  });

  it.each<[number | null, string]>([[1, 'Trend: Correction · Stress · 1 session'], [null, 'Trend: Correction · Stress']])(
    'words the trend lead for since %s', (since, lead) => {
      banner.set({ ...BANNER, since });
      expect(texts(host(mount()), '.trend-lead')).toEqual([lead]);
    });

  it('shows the intraday segment alone when the regime is normal', () => {
    segment.set(SEGMENT);
    expect(texts(host(mount()), '.status-trend p')).toEqual(['Intraday: Down since 11:15 ET']);
  });

  it('heads the indices with one market-wide phase line', () => {
    expect(texts(host(mount()), '.status-indices .status-phase')).toEqual(['After hours']);
  });

  it('claims no phase before a market status arrives', () => {
    marketStatus.set(null);
    expect(texts(host(mount()), '.status-phase')).toEqual(['Market unknown']);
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

  it('lays out states, trend, indices, the four rows, voice, then Open activity', () => {
    banner.set(BANNER);
    const el = host(mount({ botAlive: false, regime: BANNER }));
    expect([...el.children].map((child) => child.classList[0]))
      .toEqual(['status-states', 'status-trend', 'status-indices', 'status-rows', 'status-voice', 'status-activity']);
  });

  it('words the four rows and links each to the page that owns it', () => {
    const el = host(mount({}, 'engaged'));
    const links = [...el.querySelectorAll<HTMLAnchorElement>('nav.status-rows a.status-row')];
    expect(links.map((a) => a.dataset['row'])).toEqual(['scan', 'risk', 'awaiting', 'killswitch']);
    expect(links.map((a) => a.getAttribute('href'))).toEqual(['/system', '/risk', '/trades?status=PENDING', '/risk']);
    expect(texts(el, 'a.status-row')).toEqual([
      `Last scan ${liveTime(ago(6), new Date(NOW))}`, heatStripText(HEAT, '$'), '3 orders waiting', 'Killswitch engaged',
    ]);
    expect(links.every((a) => a.classList.contains('sb-hit'))).toBe(true);
  });

  it('sends a viewer to the Dashboard for the last scan (System is admin-only)', () => {
    isAdmin.set(false);
    expect(host(mount()).querySelector('a.status-row[data-row="scan"]')!.getAttribute('href')).toBe('/dashboard');
  });

  it.each<[KillswitchState, string]>([['engaged', 'Killswitch engaged'], ['unknown', 'Killswitch unknown'], ['off', 'Killswitch off']])(
    'words the killswitch row %s', (state, text) => expect(texts(host(mount({}, state)), 'a[data-row="killswitch"]')).toEqual([text]));

  it('holds the voice chip in the menu', () => {
    expect(texts(host(mount()), '.status-voice sb-voice-chip button')).toEqual(['Voice on']);
  });

  it('asks for the activity drawer from Open activity', () => {
    const fixture = mount();
    const asked = vi.fn();
    fixture.componentInstance.activityRequested.subscribe(asked);
    const button = host(fixture).querySelector<HTMLButtonElement>('button.status-activity')!;
    expect(button.textContent!.trim()).toBe('Open activity');
    expect(button.classList).toContain('secondary');
    button.click();
    expect(asked).toHaveBeenCalledTimes(1);
  });

  it('gives each row a control-height target', () => {
    expect(ruleBody(componentCss('app/shell/status/status-menu.ts'), '.status-row')).toContain('min-height: var(--control-h)');
  });
});
