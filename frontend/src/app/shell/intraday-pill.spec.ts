import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { intradayResponse, utc } from '../stores/intraday-trend.fixture';
import { IntradaySegment, intradaySegment } from '../stores/intraday-trend.store';
import { componentCss } from '../ui/testing/component-css';
import { IntradayPill } from './intraday-pill';

const DOWN = intradaySegment(intradayResponse())!;
const flat = (el: Element | null) => (el?.textContent ?? '').replace(/\s+/g, ' ').trim();
const empty = (el: HTMLElement) => el.innerHTML.replace(/<!--[\s\S]*?-->/g, '').trim();

describe('sb-intraday-pill (v259, phone top bar)', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  function render(segment: IntradaySegment | null): HTMLElement {
    const fixture = TestBed.createComponent(IntradayPill);
    fixture.componentRef.setInput('segment', segment);
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('renders nothing without a segment (gate off, loading, error)', () => {
    expect(empty(render(null))).toBe('');
  });

  it('shows arrow and time on a native button whose name is the full text', () => {
    const el = render(DOWN);
    const button = el.querySelector('button.intraday-pill')!;
    expect(button.getAttribute('type')).toBe('button');
    expect(button.getAttribute('aria-label')).toBe('Intraday: Down since 11:15 ET');
    expect(button.getAttribute('aria-expanded')).toBe('false');
    expect(button.getAttribute('data-tone')).toBe('neg');
    expect(flat(button.querySelector('.face'))).toBe('↓ 11:15 ET');
    expect(button.querySelector('[aria-hidden="true"]')?.textContent).toBe('↓');
    expect((el.querySelector('.intraday-pill-text') as HTMLElement).hidden).toBe(true);
  });

  it('shows the label when the state carries no time', () => {
    const neutral = intradaySegment(intradayResponse({ state: { state: 'NEUTRAL', since: null } }))!;
    const button = render(neutral).querySelector('button.intraday-pill')!;
    expect(flat(button.querySelector('.face'))).toBe('→ Neutral');
    expect(button.getAttribute('data-tone')).toBe('muted');
  });

  it('opens the full text on a tap and closes it on a second tap or Escape', () => {
    const el = render(intradaySegment(intradayResponse({ state: { state: 'UP', since: utc(19, 30) } })));
    const button = el.querySelector<HTMLButtonElement>('button.intraday-pill')!;
    const text = el.querySelector(`#${button.getAttribute('aria-controls')}`) as HTMLElement;
    button.click();
    TestBed.tick();
    expect([button.getAttribute('aria-expanded'), text.hidden]).toEqual(['true', false]);
    expect(text.textContent?.trim()).toBe('Intraday: Up since 14:30 ET');
    button.click();
    TestBed.tick();
    expect(text.hidden).toBe(true);
    button.click();
    TestBed.tick();
    button.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    TestBed.tick();
    expect([button.getAttribute('aria-expanded'), text.hidden]).toEqual(['false', true]);
  });

  it('keeps a 44px target around a 24px face and hides its host from 640px', () => {
    const css = componentCss('app/shell/intraday-pill.ts');
    expect(css).toMatch(/\.intraday-pill \{[^}]*min-height: 44px;/);
    expect(css).toMatch(/\.intraday-pill \{[^}]*min-width: 44px;/);
    expect(css).toMatch(/\.face \{[^}]*height: 24px;/);
    expect(css).toMatch(/\.face \{[^}]*white-space: nowrap;/);
    expect(css).toMatch(/@media \(min-width: 640px\) \{\s*:host \{\s*display: none;\s*\}/);
  });
});
