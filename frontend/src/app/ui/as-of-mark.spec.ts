import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { PageLoader } from '../routing/page-loader.service';
import { PageMemoryService, ServedMark } from '../routing/page-memory.service';
import { AsOfMark, asOfText } from './as-of-mark';
import { componentCss, ruleBody } from './testing/component-css';

const T = Date.parse('2026-11-26T14:07:30Z');
const mark = (status: ServedMark['status']): ServedMark => ({ key: '/trades', fetchedAt: T, status });

describe('asOfText (v249)', () => {
  it('reads "as of HH:MM · updating" in the zone it is given', () => {
    expect(asOfText(mark('updating'), 'UTC')).toBe('as of 14:07 · updating');
    expect(asOfText(mark('updating'), 'Europe/Berlin')).toBe('as of 15:07 · updating');
  });

  it('reads "refresh failed" once the background load failed', () => {
    expect(asOfText(mark('failed'), 'UTC')).toBe('as of 14:07 · refresh failed');
  });

  it("defaults to the viewer's own zone, like every other admin time", () => {
    const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    expect(asOfText(mark('updating'))).toBe(asOfText(mark('updating'), zone));
  });
});

describe('sb-as-of-mark (v249)', () => {
  let memory: PageMemoryService;
  let retry: ReturnType<typeof vi.fn>;
  let fixture: ComponentFixture<AsOfMark>;
  let el: HTMLElement;

  const settle = async (): Promise<void> => {
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
  };
  const line = (): HTMLElement => el.querySelector<HTMLElement>('.as-of')!;
  const polite = (): HTMLElement => el.querySelector<HTMLElement>('.as-of-live')!;
  const alerts = (): HTMLElement[] => [...el.querySelectorAll<HTMLElement>('[role="alert"]')];

  beforeEach(async () => {
    retry = vi.fn();
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), { provide: PageLoader, useValue: { retry } }],
    });
    memory = TestBed.inject(PageMemoryService);
    fixture = TestBed.createComponent(AsOfMark);
    el = fixture.nativeElement as HTMLElement;
    await settle();
  });

  it('keeps an empty polite live region inside the reserved line when no page is served from memory', () => {
    expect(line()).not.toBeNull();
    expect(line().hasAttribute('aria-live')).toBe(false);
    expect(polite().parentElement).toBe(line());
    expect(polite().getAttribute('aria-live')).toBe('polite');
    expect(line().textContent!.trim()).toBe('');
    expect(alerts()).toHaveLength(0);
    expect(el.querySelector('button')).toBeNull();
  });

  it('shows "as of HH:MM · updating" on a page served from memory, with no Retry', async () => {
    memory.showServed('/trades', T);
    await settle();
    expect(el.querySelector('.as-of-text')!.textContent!.trim()).toBe(asOfText(mark('updating')));
    expect(line().classList.contains('as-of--failed')).toBe(false);
    expect(el.querySelector('.glyph')).toBeNull();
    expect(el.querySelector('button')).toBeNull();
    expect(alerts()).toHaveLength(0);
    expect(polite().textContent!.trim()).toBe(asOfText(mark('updating')));
  });

  it('clears when the background load settles cleanly', async () => {
    memory.showServed('/trades', T);
    await settle();
    memory.settleServed('/trades', true);
    await settle();
    expect(line().textContent!.trim()).toBe('');
  });

  it('turns to "refresh failed" with a glyph and words, never colour alone, and Retry runs the page refresh', async () => {
    memory.showServed('/trades', T);
    memory.settleServed('/trades', false);
    await settle();
    expect(line().classList.contains('as-of--failed')).toBe(true);
    const glyph = el.querySelector('.glyph')!;
    expect(glyph.getAttribute('aria-hidden')).toBe('true');
    expect(glyph.textContent).toBe('⚠︎');
    expect(el.querySelector('.as-of-text')!.textContent!.trim()).toBe(asOfText(mark('failed')));
    const button = el.querySelector<HTMLButtonElement>('button.retry')!;
    expect(button.type).toBe('button');
    expect(button.textContent!.trim()).toBe('Retry');
    button.click();
    expect(retry).toHaveBeenCalledTimes(1);
  });

  it('gives Retry a 44 px target without growing the reserved line', () => {
    const source = readFileSync(join(process.cwd(), 'src/app/ui/as-of-mark.ts'), 'utf8');
    expect(source).toContain('class="retry sb-hit"');
    const css = componentCss('app/ui/as-of-mark.ts');
    expect(ruleBody(css, '.retry')).toContain('--hit-min: 44px;');
    expect(ruleBody(css, '.as-of')).toContain('min-height: calc(var(--text-micro) * 1.5);');
    expect(ruleBody(css, '.as-of')).not.toContain('gap:');
    expect(ruleBody(css, '.as-of > span')).toContain('gap: 0 var(--space-6);');
    expect(ruleBody(css, '.as-of > span')).toContain('display: inline-flex;');
  });

  it('announces "refresh failed" as one alert, outside any live region, with the polite region empty (v269)', async () => {
    memory.showServed('/trades', T);
    memory.settleServed('/trades', false);
    await settle();
    expect(alerts()).toHaveLength(1);
    const alert = alerts()[0];
    expect(alert.parentElement).toBe(line());
    expect(alert.closest('[aria-live]')).toBeNull();
    expect(alert.querySelector('.as-of-text')!.textContent!.trim()).toBe(asOfText(mark('failed')));
    expect(alert.querySelector('.glyph')!.getAttribute('aria-hidden')).toBe('true');
    expect(alert.querySelector('button.retry')).not.toBeNull();
    expect(polite().textContent!.trim()).toBe('');
    expect(el.querySelectorAll('.as-of-text')).toHaveLength(1);
  });

  it('creates a new alert for a second failure after Retry (v269)', async () => {
    memory.showServed('/trades', T);
    memory.settleServed('/trades', false);
    await settle();
    const first = alerts()[0];
    el.querySelector<HTMLButtonElement>('button.retry')!.click();
    memory.showServed('/trades', T);
    await settle();
    expect(alerts()).toHaveLength(0);
    memory.settleServed('/trades', false);
    await settle();
    expect(alerts()).toHaveLength(1);
    expect(alerts()[0]).not.toBe(first);
  });

  it('handles Retry with no bar heading on screen without throwing, and leaves focus where it was (v269, v277)', async () => {
    const elsewhere = document.createElement('button');
    document.body.appendChild(elsewhere);
    elsewhere.focus();
    memory.showServed('/trades', T);
    memory.settleServed('/trades', false);
    await settle();
    expect(() => el.querySelector<HTMLButtonElement>('button.retry')!.click()).not.toThrow();
    expect(retry).toHaveBeenCalledTimes(1);
    expect(document.activeElement).toBe(elsewhere);
    elsewhere.remove();
  });

  it("hands focus to the bar's h1 before Retry runs (v277 §3.1)", async () => {
    const top = document.createElement('header');
    top.className = 'topbar';
    top.innerHTML = '<h1 class="bar-title">Trades</h1>';
    document.body.appendChild(top);
    let focusedAtRetry: Element | null = null;
    retry.mockImplementation(() => { focusedAtRetry = document.activeElement; });
    memory.showServed('/trades', T);
    memory.settleServed('/trades', false);
    await settle();
    el.querySelector<HTMLButtonElement>('button.retry')!.click();
    const h1 = top.querySelector('h1')!;
    expect(focusedAtRetry).toBe(h1);
    expect(h1.getAttribute('tabindex')).toBe('-1');
    expect(retry).toHaveBeenCalledTimes(1);
    top.remove();
  });
});
