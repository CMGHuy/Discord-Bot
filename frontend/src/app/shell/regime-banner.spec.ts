import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { WritableSignal, provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { IntradaySegment, IntradayTrendStore, intradaySegment } from '../stores/intraday-trend.store';
import { intradayResponse, utc } from '../stores/intraday-trend.fixture';
import { RegimeBanner, RegimeStore } from '../stores/regime.store';
import { componentCss } from '../ui/testing/component-css';
import { RegimeBannerComponent } from './regime-banner';

const NUMBERS = 'SPY −5.7% vs SMA200 · −9.3% vs SMA50 · VIX 37.6';
const READING: RegimeBanner = {
  kind: 'reading', tone: 'correction', label: 'Correction · Stress', since: 6, numbers: NUMBERS,
  words: 'Dip in an uptrend, high volatility.', pullback: false,
  accessibleName: `Regime Correction, stress, 6 sessions; ${NUMBERS}`,
};
const DOWN = intradaySegment(intradayResponse())!;
const UP = intradaySegment(intradayResponse({ state: { state: 'UP', since: utc(19, 30) } }))!;
const NEUTRAL = intradaySegment(intradayResponse({ state: { state: 'NEUTRAL', since: null } }))!;
const empty = (el: HTMLElement) => el.innerHTML.replace(/<!--[\s\S]*?-->/g, '').trim();

describe('sb-regime-banner', () => {
  let banner: WritableSignal<RegimeBanner | null>;
  let segment: WritableSignal<IntradaySegment | null>;

  beforeEach(() => {
    banner = signal<RegimeBanner | null>(null);
    segment = signal<IntradaySegment | null>(null);
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(),
                  { provide: RegimeStore, useValue: { banner, status: signal('ready'), refresh: () => undefined } },
                  { provide: IntradayTrendStore, useValue: { segment } }],
    });
  });

  function render(value: RegimeBanner | null, seg: IntradaySegment | null = null): HTMLElement {
    banner.set(value);
    segment.set(seg);
    const fixture = TestBed.createComponent(RegimeBannerComponent);
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('renders nothing without a banner (NORMAL, off, loading, error)', () => {
    expect(empty(render(null))).toBe('');
  });

  it('shows the muted no-reading line on UNKNOWN, with no control', () => {
    const el = render({ ...READING, kind: 'none', tone: 'muted', label: 'No reading', since: null,
                        numbers: null, words: null, accessibleName: 'Regime: no reading' });
    expect(el.querySelector('[role="status"]')?.textContent?.trim()).toBe('Regime: no reading');
    expect(el.querySelector('button')).toBeNull();
  });

  it('shows the Trend: prefix, the label, the count and the numbers on a collapsed native button', () => {
    const button = render(READING).querySelector('button')!;
    expect(button.getAttribute('type')).toBe('button');
    expect(button.hasAttribute('sb-button')).toBe(true);
    expect([...button.classList]).toEqual(expect.arrayContaining(['regime-toggle', 'ghost']));
    expect(button.getAttribute('aria-expanded')).toBe('false');
    expect(button.getAttribute('aria-label')).toBe(READING.accessibleName);
    expect(button.querySelector('.lead')?.textContent?.trim()).toBe('Trend: Correction · Stress');
    expect(button.querySelector('.lead sb-icon.glyph')).not.toBeNull();
    expect(button.querySelector('.since')?.textContent?.trim()).toBe('since 6 sessions');
    expect(button.querySelector('.numbers')?.textContent?.trim()).toBe(NUMBERS);
    expect(button.querySelector('sb-chip')).toBeNull();
  });

  it('toggles aria-expanded and the plain-words panel (a native button: Enter and Space click it)', () => {
    const el = render(READING);
    const button = el.querySelector('button')!;
    const panel = el.querySelector(`#${button.getAttribute('aria-controls')}`) as HTMLElement;
    expect(panel.hidden).toBe(true);
    button.click();
    TestBed.tick();
    expect(button.getAttribute('aria-expanded')).toBe('true');
    expect(panel.hidden).toBe(false);
    expect(panel.textContent).toContain('Dip in an uptrend, high volatility.');
    expect(panel.textContent).toContain(NUMBERS);
    button.click();
    TestBed.tick();
    expect(button.getAttribute('aria-expanded')).toBe('false');
  });

  it('adds the Pullback watch chip on a pullback day and singularises one session', () => {
    const button = render({ ...READING, label: 'Correction', since: 1, pullback: true }).querySelector('button')!;
    expect(button.querySelector('sb-chip')?.textContent?.trim()).toBe('Pullback watch');
    expect(button.querySelector('.since')?.textContent?.trim()).toBe('since 1 session');
  });

  it('omits the count and the numbers when they are null', () => {
    const button = render({ ...READING, since: null, numbers: null }).querySelector('button')!;
    expect(button.querySelector('.since')).toBeNull();
    expect(button.querySelector('.numbers')).toBeNull();
  });

  it('keeps a 44px target at every width, hides the inline numbers on a phone, and uses no glyph', () => {
    const src = readFileSync(join(process.cwd(), 'src/app/shell/regime-banner.ts'), 'utf8');
    const srcCss = componentCss('app/shell/regime-banner.ts');
    expect(srcCss).toMatch(/\.regime-toggle \{[^}]*min-height: 44px;/);
    expect(srcCss).toMatch(/@media \(max-width: 639px\) \{[^}]*\.numbers \{\s*display: none;\s*\}/);
    expect(src).not.toMatch(/[⚠✕✖↓↑]/);
  });

  it('shows the intraday segment alone on a NORMAL day, when the daily part is hidden', () => {
    const el = render(null, DOWN);
    const seg = el.querySelector('.intraday-seg')!;
    expect(seg.textContent?.trim()).toBe('Intraday: Down since 11:15 ET');
    expect(seg.getAttribute('role')).toBe('status');
    expect(seg.getAttribute('data-tone')).toBe('neg');
    expect(el.querySelector('.regime-strip')).toBeNull();
  });

  it('puts the intraday segment right after the daily strip when both show', () => {
    const el = render(READING, UP);
    expect(el.querySelector('.regime-strip + .intraday-seg')?.textContent?.trim()).toBe('Intraday: Up since 14:30 ET');
    expect(el.querySelector('.intraday-seg')?.getAttribute('data-tone')).toBe('pos');
    expect(el.querySelector('.regime-toggle')?.getAttribute('aria-label')).toBe(READING.accessibleName);
  });

  it('greys a Neutral reading and shows it without a time', () => {
    const seg = render(null, NEUTRAL).querySelector('.intraday-seg')!;
    expect([seg.textContent?.trim(), seg.getAttribute('data-tone')]).toEqual(['Intraday: Neutral', 'muted']);
  });

  it('gives the segment a 44px line and leaves it to the phone pill below 640px', () => {
    const srcCss = componentCss('app/shell/regime-banner.ts');
    expect(srcCss).toMatch(/\.intraday-seg \{[^}]*min-height: 44px;/);
    expect(srcCss).toMatch(/@media \(max-width: 639px\) \{[^@]*\.intraday-seg \{\s*display: none;\s*\}/);
  });
});
