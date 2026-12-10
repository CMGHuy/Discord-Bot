import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { componentCss } from '../testing/component-css';
import { CARD_WIDTH_PX, ChartCard, ChartInfoStrip } from './chart-info';
import { CrosshairFields } from './crosshair-info';

const F: CrosshairFields = { date: 'Wed 11 Nov 2026', holdDay: 8, holdTotal: 12, open: 103, high: 105.5,
  low: 102.25, close: 104.8, rFromEntry: 1.2, toTargetPct: 4.96 };

beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

describe('sb-chart-info-strip (v255 §1.4, D5)', () => {
  it('shows the plan line and the crosshair reading in a live region', () => {
    const fixture = TestBed.createComponent(ChartInfoStrip);
    fixture.componentRef.setInput('planStrip', 'E 100.00 0R · SL 96.00 −1R');
    fixture.componentRef.setInput('fields', F);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('.plan')?.textContent?.trim()).toBe('E 100.00 0R · SL 96.00 −1R');
    const reading = el.querySelector('.reading')!;
    expect(reading.getAttribute('aria-live')).toBe('polite');
    expect(reading.textContent).toContain('day 8 of 12');
    expect(reading.textContent).toContain('+1.2R from entry');
  });

  it('keeps the live region empty with no crosshair, and drops the plan line without a plan', () => {
    const fixture = TestBed.createComponent(ChartInfoStrip);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('.plan')).toBeNull();
    expect(el.querySelector('.reading')?.textContent?.trim()).toBe('');
  });

  // A reading must not grow the strip: the plot below would move under the
  // finger during a long-press.
  it('reserves the reading before there is one: one line, three on a phone', () => {
    const css = componentCss('app/ui/chart/chart-info.ts', 'sb-chart-info-strip');
    expect(css).toMatch(/\.reading\s*\{[^}]*min-height:\s*1lh/);
    expect(css).toMatch(/@media \(max-width:\s*639px\)\s*\{\s*\.reading\s*\{[^}]*min-height:\s*3lh/);
  });

  it('wraps instead of scrolling sideways', () => {
    expect(componentCss('app/ui/chart/chart-info.ts', 'sb-chart-info-strip')).toMatch(/overflow-wrap:\s*anywhere/);
  });
});

describe('sb-chart-card (v255 §1.4)', () => {
  function card(side: 'left' | 'right') {
    const fixture = TestBed.createComponent(ChartCard);
    fixture.componentRef.setInput('fields', F);
    fixture.componentRef.setInput('x', 120);
    fixture.componentRef.setInput('y', 40);
    fixture.componentRef.setInput('side', side);
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('prints every crosshair line at the crosshair, hidden from assistive tech', () => {
    const el = card('right');
    expect([...el.querySelectorAll('.line')].map((l) => l.textContent?.trim())).toEqual([
      'Wed 11 Nov 2026 · day 8 of 12', 'O 103.00 H 105.50 L 102.25 C 104.80', '+1.2R from entry · 5.0% to target',
    ]);
    expect(el.getAttribute('aria-hidden')).toBe('true');
    expect(el.style.left).toBe('120px');
    expect(el.style.top).toBe('40px');
    expect(el.classList).not.toContain('left');
  });

  it('flips to the left side', () => {
    expect(card('left').classList).toContain('left');
  });

  it('never takes the pointer from the chart', () => {
    expect(componentCss('app/ui/chart/chart-info.ts', 'sb-chart-card')).toMatch(/pointer-events:\s*none/);
  });

  it('is as wide as CARD_WIDTH_PX, so a four-digit OHLC line fits without spilling', () => {
    expect(CARD_WIDTH_PX).toBe(260);
    expect(componentCss('app/ui/chart/chart-info.ts', 'sb-chart-card')).toMatch(
      new RegExp(`width:\\s*${CARD_WIDTH_PX}px`),
    );
  });
});
