import { provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { TapeShock } from '../../api/models';
import { RegimeBanner } from '../../stores/regime.store';
import { componentCss, ruleBody } from '../../ui/testing/component-css';
import { StatusInput, statusEntries } from '../live/live-state';
import { STATUS_BANNER_TEXT, StatusBanners } from './status-banners';

const NOW = Date.parse('2026-10-29T13:00:00Z');
const calm: StatusInput = {
  killswitch: 'off', botAlive: true, streamState: 'live', lastSuccess: new Date(NOW - 120_000).toISOString(), now: NOW,
  sessionActive: true, utilisationPct: 50, shock: null, pricesPaused: false, regime: null, intraday: null, phase: 'regular',
};
const SHOCK: TapeShock = {
  label: 'SHOCK', since: null, as_of: null, breadth_pct: null, sectors_down: null, sectors_total: null, spy_atr_move: null,
  qqq_atr_move: null, vix_level: null, vix_chg_pct: null, vix_missing: false,
};
const REGIME: RegimeBanner = {
  kind: 'reading', tone: 'correction', label: 'Correction', since: 3, numbers: null, words: null, pullback: false, accessibleName: 'Regime Correction',
};

function mount(change: Partial<StatusInput> = {}): ComponentFixture<StatusBanners> {
  TestBed.resetTestingModule(); // some tests mount more than once
  TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  const fixture = TestBed.createComponent(StatusBanners);
  fixture.componentRef.setInput('entries', statusEntries({ ...calm, ...change }));
  fixture.detectChanges();
  return fixture;
}
const banners = (fixture: ComponentFixture<StatusBanners>) =>
  [...(fixture.nativeElement as HTMLElement).querySelectorAll<HTMLElement>('div.status-banner')];
const kinds = (fixture: ComponentFixture<StatusBanners>) => banners(fixture).map((b) => b.getAttribute('data-kind'));

describe('StatusBanners: ranks 2 to 4 as full-width banners (v277 §3.2, correction 5)', () => {
  it('draws nothing on a calm book', () => {
    const fixture = mount();
    expect(banners(fixture)).toEqual([]);
    expect((fixture.nativeElement as HTMLElement).children).toHaveLength(0);
  });

  it.each<[Partial<StatusInput>, 'bot-down' | 'disconnected' | 'shock', 'alert' | 'status']>([
    [{ botAlive: false }, 'bot-down', 'alert'],
    [{ streamState: 'dead' }, 'disconnected', 'alert'],
    [{ shock: SHOCK }, 'shock', 'status'],
  ])('%o raises the %s banner, its words beside the risk glyph, as role=%s', (change, kind, role) => {
    const [banner, ...rest] = banners(mount(change));
    expect(rest).toEqual([]);
    expect(banner.getAttribute('data-kind')).toBe(kind);
    expect(banner.getAttribute('role')).toBe(role);
    expect(banner.textContent!.trim()).toBe(STATUS_BANNER_TEXT[kind]);
    expect(banner.firstElementChild!.matches('sb-icon.glyph[name="risk"]')).toBe(true);
  });

  it('stacks every raised banner worst first', () => {
    expect(kinds(mount({ shock: SHOCK, streamState: 'dead', botAlive: false }))).toEqual(['bot-down', 'disconnected', 'shock']);
  });

  it('leaves ranks 1 and 5 to the killswitch strip and the refresher banner, and raises none for ranks 6 to 9', () => {
    expect(kinds(mount({ killswitch: 'engaged' }))).toEqual([]);
    expect(kinds(mount({ killswitch: 'unknown' }))).toEqual([]);
    expect(kinds(mount({ pricesPaused: true }))).toEqual([]);
    expect(kinds(mount({ streamState: 'degraded', utilisationPct: 130, regime: REGIME }))).toEqual([]);
  });

  it('raises no shock banner for RECOVERY or NORMAL', () => {
    expect(kinds(mount({ shock: { ...SHOCK, label: 'RECOVERY' } }))).toEqual([]);
    expect(kinds(mount({ shock: { ...SHOCK, label: 'NORMAL' } }))).toEqual([]);
  });

  it('follows the entries: a banner goes when its state clears', () => {
    const fixture = mount({ botAlive: false });
    fixture.componentRef.setInput('entries', statusEntries(calm));
    fixture.detectChanges();
    expect(banners(fixture)).toEqual([]);
  });

  it('words each banner in sentence case, naming what the trader loses', () => {
    expect(STATUS_BANNER_TEXT).toEqual({
      'bot-down': 'Bot down: fills and stops are not being tracked',
      disconnected: 'Disconnected: this page has stopped updating, so fills and stops may be out of date',
      shock: 'Market shock: a broad sell-off across indices and sectors',
    });
  });
});

describe('StatusBanners styles', () => {
  const css = componentCss('app/shell/status/status-banners.ts');
  it('reads --neg for ranks 2 and 3 and --warn for rank 4, never the other way round', () => {
    expect(ruleBody(css, ".status-banner[data-kind='bot-down'],\n.status-banner[data-kind='disconnected']")).toContain('color: var(--neg)');
    expect(ruleBody(css, ".status-banner[data-kind='shock']")).toContain('color: var(--warn)');
  });
  it('is a full-width strip in the bar family: no capitals, no tracking, no animation', () => {
    expect(ruleBody(css, '.status-banner')).toContain('text-align: center');
    expect(css).not.toMatch(/text-transform:\s*uppercase/);
    expect(css).not.toMatch(/letter-spacing/);
    expect(css).not.toMatch(/animation|@keyframes/);
  });
});
