import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { Icon } from '../../ui/icon';
import { FOLDED_LIVE_PX } from '../../ui/split-host';
import { componentCss } from '../../ui/testing/component-css';
import { liveSummaryLabel } from './live-edge-tab';
import { LiveFoldStrip } from './live-fold-strip';
import { LiveWarning } from './live-state';

const HEAT = 'Heat 2,010 € · 4.2% / 6%';

describe('LiveFoldStrip (spec v254 §1.2)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  function mount(warnings: LiveWarning[], awaitingCount: number | null = 3) {
    const fixture = TestBed.createComponent(LiveFoldStrip);
    fixture.componentRef.setInput('warnings', warnings);
    fixture.componentRef.setInput('heatText', HEAT);
    fixture.componentRef.setInput('awaitingCount', awaitingCount);
    fixture.detectChanges();
    const button = (fixture.nativeElement as HTMLElement).querySelector<HTMLButtonElement>('button.fold-strip')!;
    return { fixture, button };
  }

  it('shows the status dot, the heat and the awaiting count, each with an icon', () => {
    const { button } = mount([]);
    expect(button.querySelector('.dot')).not.toBeNull();
    expect(button.querySelector('.heat sb-icon')).not.toBeNull();
    expect(button.querySelector('.heat .figure')!.textContent!.trim()).toBe(HEAT);
    expect(button.querySelector('.awaiting sb-icon')).not.toBeNull();
    expect(button.querySelector('.awaiting .count')!.textContent!.trim()).toBe('3');
    expect(button.querySelector('.warnings')).toBeNull();
    expect(button.classList).not.toContain('warn');
  });

  it('tones itself and counts the warnings, naming each in its label', () => {
    const { button } = mount(['heat-near-cap', 'bot-down']);
    expect(button.classList).toContain('warn');
    expect(button.querySelector('.warnings .count')!.textContent!.trim()).toBe('2');
    expect(button.getAttribute('aria-label')).toBe(liveSummaryLabel(['heat-near-cap', 'bot-down'], HEAT, 3));
  });

  it('marks warnings with the warning glyph and heat with another', () => {
    const { button } = mount(['bot-down']);
    const paths = (selector: string) => button.querySelector(`${selector} sb-icon`)!.innerHTML;
    const warning = TestBed.createComponent(Icon);
    warning.componentRef.setInput('name', 'risk');
    warning.componentRef.setInput('title', '');
    warning.detectChanges();
    const drawn = (warning.nativeElement as HTMLElement).innerHTML;
    const d = (html: string) => [...html.matchAll(/ d="([^"]+)"/g)].map(([, path]) => path);
    expect(d(paths('.warnings'))).toEqual(d(drawn));
    expect(d(paths('.heat'))).not.toEqual(d(drawn));
  });

  it('drops the awaiting item when the count is unknown', () => {
    const { button } = mount([], null);
    expect(button.querySelector('.awaiting')).toBeNull();
    expect(button.getAttribute('aria-label')).toBe(`Open the live dock. ${HEAT}`);
  });

  it('asks to expand on a tap', () => {
    const { fixture, button } = mount([]);
    let expanded = 0;
    fixture.componentInstance.expand.subscribe(() => (expanded += 1));
    button.click();
    expect(expanded).toBe(1);
  });

  it('is exactly the folded width, full height', () => {
    const css = componentCss('app/shell/live/live-fold-strip.ts');
    expect(css).toMatch(new RegExp(`\\.fold-strip\\s*\\{[^}]*width:\\s*${FOLDED_LIVE_PX}px`));
    expect(css).toMatch(/\.fold-strip\s*\{[^}]*height:\s*100%/);
  });
});
