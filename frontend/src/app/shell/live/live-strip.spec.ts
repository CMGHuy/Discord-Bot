import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { LiveWarning, warningLabel } from './live-state';
import { LiveStrip } from './live-strip';
import { componentCss } from '../../ui/testing/component-css';

const NOW = new Date('2026-10-29T13:00:00Z');
const ago = (min: number) => new Date(NOW.getTime() - min * 60_000).toISOString();
const HEAT = 'Heat 2,010 € · 4.2% / 6%';
const ALL: LiveWarning[] = ['heat-near-cap', 'over-cap', 'stale', 'disconnected', 'bot-down', 'killswitch'];

describe('LiveStrip (v203)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  function mount(warnings: LiveWarning[], awaitingCount: number | null = 3, lastSuccess: string | null = ago(6)) {
    const fixture = TestBed.createComponent(LiveStrip);
    fixture.componentRef.setInput('warnings', warnings);
    fixture.componentRef.setInput('heatText', HEAT);
    fixture.componentRef.setInput('awaitingCount', awaitingCount);
    fixture.componentRef.setInput('lastSuccess', lastSuccess);
    fixture.componentRef.setInput('now', NOW);
    fixture.detectChanges();
    return { fixture, button: (fixture.nativeElement as HTMLElement).querySelector<HTMLButtonElement>('button.live-strip')! };
  }
  const text = (button: HTMLElement, selector: string) => button.querySelector(selector)?.textContent?.trim() ?? null;

  it('reads dot, scan age, heat, awaiting count and Live ›, in that order', () => {
    const { button } = mount([]);
    expect([...button.children].map((child) => child.className.split(' ')[0])).toEqual(['dot', 'age', 'heat', 'count', 'go']);
    expect(text(button, '.age')).toBe('6m ago');
    expect(text(button, '.heat')).toBe(HEAT);
    expect(text(button, '.count-words')).toBe('awaiting order');
    expect(text(button, '.count-unit')).toBe('to order');
    expect(text(button, '.go')).toBe('Live ›');
    expect(button.classList).not.toContain('warn');
    expect(button.querySelector('sb-icon.glyph')).toBeNull();
    expect(button.classList).toContain('sb-hit');
    expect(button.getAttribute('aria-haspopup')).toBe('dialog');
    expect(button.getAttribute('aria-label')).toBe(`Open the live dock. ${HEAT}. 3 awaiting order. Last scan 6m ago`);
  });

  it.each(ALL)('takes the edge tab warning tone and names %s', (warning) => {
    const { button } = mount([warning]);
    expect(button.classList).toContain('warn');
    expect(button.querySelector('sb-icon.glyph')).not.toBeNull();
    expect(button.querySelector('.dot')).toBeNull();
    expect(button.getAttribute('aria-label')).toContain(`Warning: ${warningLabel(warning)}`);
  });

  it('turns the heat amber only for a heat warning', () => {
    expect(mount(['heat-near-cap']).button.querySelector('.heat')!.classList).toContain('near');
    expect(mount(['over-cap']).button.querySelector('.heat')!.classList).toContain('near');
    expect(mount(['stale']).button.querySelector('.heat')!.classList).not.toContain('near');
  });

  it('says No scan yet without a success, and omits the count before /live answers', () => {
    const { button } = mount([], null, null);
    expect(text(button, '.age')).toBe('No scan yet');
    expect(button.querySelector('.count')).toBeNull();
  });

  it('shows only the awaiting count on a phone, so the warning words fit', () => {
    const { button } = mount(['over-cap']);
    expect(text(button, '.count-words')).toBe('awaiting order');
    const css = componentCss('app/shell/live/live-strip.ts');
    expect(css).toMatch(/@media[^{]*\{\s*\.count-words\s*\{\s*display:\s*none/);
    expect(button.getAttribute('aria-label')).toContain('3 awaiting order');
  });

  it('v277: on a phone the count carries a short unit, dropped only when the over-cap words need the room', () => {
    const zero = mount([], 0).button;
    expect(zero.querySelector('.count')!.firstChild!.textContent!.trim()).toBe('0');
    expect(text(zero, '.count-unit')).toBe('to order');
    expect(zero.classList).not.toContain('over-cap');
    expect(mount(['stale']).button.classList).not.toContain('over-cap');
    expect(mount(['over-cap']).button.classList).toContain('over-cap');
    const css = componentCss('app/shell/live/live-strip.ts');
    expect(css).toMatch(/\.count-unit\s*\{\s*display:\s*none/);
    expect(css).toMatch(/\.live-strip:not\(\.over-cap\) \.count-unit\s*\{\s*display:\s*inline/);
  });

  it('asks for the sheet on a tap', () => {
    const { fixture, button } = mount([]);
    let opened = 0;
    fixture.componentInstance.opened.subscribe(() => opened++);
    button.click();
    expect(opened).toBe(1);
  });
});
