import { provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { TapeShock } from '../../api/models';
import { RegimeBanner } from '../../stores/regime.store';
import { installDialogPolyfill } from '../../testing/dialog-polyfill';
import { Viewport, ViewportService } from '../../ui/breakpoints';
import { provideMotion } from '../../ui/motion/motion.service';
import { componentCss, ruleBody } from '../../ui/testing/component-css';
import { viewportStub } from '../../ui/testing/viewport-stub';
import { StatusEntry, StatusInput, statusEntries, statusSummary } from '../live/live-state';
import { StatusButton, statusAnnouncement, statusTone } from './status-button';

const NOW = Date.parse('2026-10-29T13:00:00Z');
const calm: StatusInput = {
  killswitch: 'off', botAlive: true, streamState: 'live', lastSuccess: new Date(NOW - 120_000).toISOString(), now: NOW,
  sessionActive: true, utilisationPct: 50, shock: null, pricesPaused: false, regime: null, intraday: null, phase: 'regular',
};
const REGIME: RegimeBanner = {
  kind: 'reading', tone: 'correction', label: 'Correction', since: 3, numbers: null, words: null, pullback: false, accessibleName: 'Regime Correction',
};
const SHOCK: TapeShock = {
  label: 'SHOCK', since: null, as_of: null, breadth_pct: null, sectors_down: null, sectors_total: null, spy_atr_move: null,
  qqq_atr_move: null, vix_level: null, vix_chg_pct: null, vix_missing: false,
};
const entriesAt = (change: Partial<StatusInput> = {}) => statusEntries({ ...calm, ...change });

function mount(viewport: Viewport, change: Partial<StatusInput> = {}): ComponentFixture<StatusButton> {
  installDialogPolyfill();
  TestBed.configureTestingModule({
    providers: [provideZonelessChangeDetection(), provideMotion(false), { provide: ViewportService, useValue: viewportStub(viewport) }],
  });
  const fixture = TestBed.createComponent(StatusButton);
  fixture.componentRef.setInput('entries', entriesAt(change));
  fixture.componentRef.setInput('killswitch', change.killswitch ?? 'off');
  fixture.detectChanges();
  return fixture;
}
const el = (fixture: ComponentFixture<StatusButton>) => fixture.nativeElement as HTMLElement;
const trigger = (fixture: ComponentFixture<StatusButton>) => el(fixture).querySelector<HTMLButtonElement>('button.status-trigger')!;
const textOf = (fixture: ComponentFixture<StatusButton>, selector: string) => el(fixture).querySelector(selector)?.textContent?.trim() ?? null;
const press = (fixture: ComponentFixture<StatusButton>) => { trigger(fixture).click(); fixture.detectChanges(); };
const update = (fixture: ComponentFixture<StatusButton>, change: Partial<StatusInput>) => {
  fixture.componentRef.setInput('entries', entriesAt(change));
  fixture.detectChanges();
  TestBed.tick();
  fixture.detectChanges();
};

describe('StatusButton: label, +n and tone (v277 §3.2)', () => {
  it('labels the button with the worst state and +n from 640px, every label in its name', () => {
    const fixture = mount('sm', { killswitch: 'engaged', botAlive: false, regime: REGIME });
    expect([textOf(fixture, '.status-label'), textOf(fixture, '.status-more')]).toEqual(['Killswitch engaged', '+2']);
    expect(trigger(fixture).getAttribute('aria-label')).toBe('Status: Killswitch engaged, Bot down, Correction, Market open');
    expect([trigger(fixture).getAttribute('aria-haspopup'), trigger(fixture).getAttribute('aria-expanded')]).toEqual(['dialog', 'false']);
    expect(trigger(fixture).classList).toContain('sb-hit');
  });

  it('uses the phone words below 640px and keeps the full name', () => {
    const fixture = mount('xs', { streamState: 'dead', utilisationPct: 130 });
    expect([textOf(fixture, '.status-label'), textOf(fixture, '.status-more')]).toEqual(['Offline', '+1']);
    expect(trigger(fixture).getAttribute('aria-label')).toBe('Status: Disconnected, Over cap, Market open');
  });

  it('reads the market phase with no count on a calm book', () => {
    const fixture = mount('lg');
    expect(textOf(fixture, '.status-label')).toBe('Market open');
    expect(el(fixture).querySelector('.status-more')).toBeNull();
  });

  it('toggles aria-expanded from the trigger', () => {
    const fixture = mount('md');
    press(fixture);
    expect(trigger(fixture).getAttribute('aria-expanded')).toBe('true');
    press(fixture);
    expect(trigger(fixture).getAttribute('aria-expanded')).toBe('false');
  });

  it.each<[Partial<StatusInput>, 'tone-neg' | 'tone-warn' | 'tone-neutral']>([
    [{ killswitch: 'unknown' }, 'tone-neg'], [{ botAlive: false }, 'tone-neg'], [{ streamState: 'dead' }, 'tone-neg'],
    [{ shock: SHOCK }, 'tone-warn'], [{ pricesPaused: true }, 'tone-warn'], [{ streamState: 'degraded' }, 'tone-warn'],
    [{ utilisationPct: 85 }, 'tone-warn'], [{ regime: REGIME }, 'tone-neutral'], [{}, 'tone-neutral'],
  ])('%o reads %s, with the risk glyph only for a warning', (change, tone) => {
    const fixture = mount('md', change);
    const host = el(fixture);
    expect(['tone-neg', 'tone-warn', 'tone-neutral'].filter((name) => host.classList.contains(name))).toEqual([tone]);
    expect(trigger(fixture).querySelector('sb-icon.glyph[name="risk"]') !== null).toBe(tone === 'tone-warn');
  });

  it.each<[number, string]>([[1, 'neg'], [3, 'neg'], [4, 'warn'], [7, 'warn'], [8, 'neutral'], [9, 'neutral']])(
    'statusTone(%s) is %s', (rank, tone) => expect(statusTone(rank as StatusEntry['rank'])).toBe(tone));
});

describe('StatusButton: announcements (v277 §3.2)', () => {
  it('announces nothing on first render', () => {
    const fixture = mount('md', { botAlive: false });
    expect([textOf(fixture, '.status-polite'), textOf(fixture, '.status-assertive')]).toEqual(['', '']);
    expect(el(fixture).querySelector('.status-polite')!.getAttribute('aria-live')).toBe('polite');
    expect(el(fixture).querySelector('.status-assertive')!.getAttribute('aria-live')).toBe('assertive');
  });

  it('announces a label change politely and the killswitch assertively', () => {
    const fixture = mount('md');
    update(fixture, { botAlive: false });
    expect(textOf(fixture, '.status-polite')).toBe('Status: Bot down');
    update(fixture, { botAlive: false, killswitch: 'engaged' });
    expect(textOf(fixture, '.status-assertive')).toBe('Killswitch engaged');
    expect(textOf(fixture, '.status-polite')).toBe('');
  });

  it('announces a second killswitch engagement, the assertive region emptied in between', () => {
    const fixture = mount('md');
    update(fixture, { killswitch: 'engaged' });
    update(fixture, {});
    expect([textOf(fixture, '.status-assertive'), textOf(fixture, '.status-polite')]).toEqual(['', 'Status: Market open']);
    update(fixture, { killswitch: 'engaged' });
    expect([textOf(fixture, '.status-assertive'), textOf(fixture, '.status-polite')]).toEqual(['Killswitch engaged', '']);
  });

  it('announces a repeated polite text after an assertive change', () => {
    const fixture = mount('md');
    update(fixture, { botAlive: false });
    update(fixture, { botAlive: false, killswitch: 'engaged' });
    expect(textOf(fixture, '.status-polite')).toBe('');
    update(fixture, { botAlive: false });
    expect([textOf(fixture, '.status-polite'), textOf(fixture, '.status-assertive')]).toEqual(['Status: Bot down', '']);
  });

  it('words each change once, and stays quiet while the label holds', () => {
    const at = (change: Partial<StatusInput>) => statusSummary(entriesAt(change));
    expect(statusAnnouncement(null, at({}))).toBeNull();
    expect(statusAnnouncement(at({}), at({}))).toBeNull();
    expect(statusAnnouncement(at({}), at({ streamState: 'dead' }))).toEqual({ assertive: false, text: 'Status: Disconnected' });
    expect(statusAnnouncement(at({}), at({ killswitch: 'unknown' }))).toEqual({ assertive: true, text: 'Killswitch unknown' });
    expect(statusAnnouncement(at({ killswitch: 'engaged' }), at({ killswitch: 'engaged', botAlive: false })))
      .toEqual({ assertive: false, text: 'Status: Killswitch engaged +1' });
  });
});

describe('StatusButton styles', () => {
  const css = componentCss('app/shell/status/status-button.ts');
  it('is a control-height target, never shouting', () => {
    expect(ruleBody(css, '.status-trigger')).toContain('min-height: var(--control-h)');
    expect(ruleBody(css, '.status-trigger')).toContain('min-width: var(--hit-min)');
    expect(css).not.toMatch(/text-transform:\s*uppercase/);
  });
  it('colours ranks 1-3 in --neg and 4-7 in --warn', () => {
    expect(ruleBody(css, ':host(.tone-neg) .status-trigger')).toContain('color: var(--neg)');
    expect(ruleBody(css, ':host(.tone-warn) .status-trigger')).toContain('color: var(--warn)');
  });
  it('hides the live regions visually, never from a screen reader', () => {
    expect(ruleBody(css, '.status-live')).toContain('clip-path: inset(50%)');
    expect(ruleBody(css, '.status-live')).not.toContain('display: none');
  });
});
