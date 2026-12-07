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

  it('keeps an empty polite live region when no page is served from memory', () => {
    expect(line()).not.toBeNull();
    expect(line().getAttribute('aria-live')).toBe('polite');
    expect(line().textContent!.trim()).toBe('');
    expect(el.querySelector('button')).toBeNull();
  });

  it('shows "as of HH:MM · updating" on a page served from memory, with no Retry', async () => {
    memory.showServed('/trades', T);
    await settle();
    expect(el.querySelector('.as-of-text')!.textContent!.trim()).toBe(asOfText(mark('updating')));
    expect(line().classList.contains('as-of--failed')).toBe(false);
    expect(el.querySelector('.glyph')).toBeNull();
    expect(el.querySelector('button')).toBeNull();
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
  });
});
