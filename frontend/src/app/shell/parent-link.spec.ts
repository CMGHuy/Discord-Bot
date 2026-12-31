import { provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router, TitleStrategy, provideRouter } from '@angular/router';
import { beforeEach, describe, expect, it } from 'vitest';

import { HeadingTitleStrategy, RouteTitleService } from '../routing/route-title.service';
import { componentCss, ruleBody } from '../ui/testing/component-css';
import { ParentLink, parentTargetFor } from './parent-link';

const CSS = componentCss('app/shell/parent-link.ts');

class Blank {}

describe('parentTargetFor (v277 §3.1, correction 1)', () => {
  it.each([
    ['/trades/812', 'NVDA #812', 'Trade detail', { label: 'Trades', link: '/trades' }],
    ['/trades/812?tab=plan', 'NVDA #812', 'Trade detail', { label: 'Trades', link: '/trades' }],
    ['/plans/5', null, 'Plan detail', { label: 'Trades', link: '/trades' }],
    ['/watchlist/NVDA', 'NVDA', 'Ticker detail', { label: 'Watchlist', link: '/watchlist' }],
    ['/calendar/2026-10-01', null, 'Calendar', { label: 'Calendar', link: '/calendar' }],
    ['/guide/glossary', 'Glossary', 'Guide', { label: 'Guide', link: '/guide' }],
  ])('names the list %s belongs to', (url, detail, title, expected) => {
    expect(parentTargetFor(url, detail, title)).toEqual(expected);
  });

  it.each([
    ['/trades', 'Trades'],
    ['/calendar?month=2026-11', 'Calendar'],
    ['/guide', 'Guide'],
    ['/insights/research', 'Research'],
    ['/system/versions', 'Versions'],
    ['/system?tab=logs', 'System'],
    ['/ui', 'UI gallery'],
  ])('is null on %s: a list page, a section, or off the nav', (url, title) => {
    expect(parentTargetFor(url, null, title)).toBeNull();
  });

  it('is null before any route has a title', () => {
    expect(parentTargetFor('/trades/812', null, '')).toBeNull();
  });
});

describe('ParentLink (sb-parent-link)', () => {
  let fixture: ComponentFixture<ParentLink>;
  let router: Router;
  let titles: RouteTitleService;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([
          { path: 'trades', component: Blank, title: 'Trades' },
          { path: 'trades/:id', component: Blank, title: 'Trade detail' },
        ]),
        { provide: TitleStrategy, useClass: HeadingTitleStrategy },
      ],
    });
    router = TestBed.inject(Router);
    titles = TestBed.inject(RouteTitleService);
    fixture = TestBed.createComponent(ParentLink);
    fixture.detectChanges();
  });

  const el = () => fixture.nativeElement as HTMLElement;
  const go = async (url: string) => {
    await router.navigateByUrl(url);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
  };

  it('draws nothing on a list page', async () => {
    await go('/trades');
    expect(el().querySelector('a')).toBeNull();
    expect(el().textContent!.trim()).toBe('');
  });

  it('links a detail page back to its list as "‹ Trades", named "Back to Trades"', async () => {
    await go('/trades/812');
    const link = el().querySelector<HTMLAnchorElement>('a.parent-link')!;
    expect(link.textContent!.trim()).toBe('‹ Trades');
    expect(link.getAttribute('aria-label')).toBe('Back to Trades');
    expect(link.getAttribute('href')).toBe('/trades');
    expect(link.classList).toContain('sb-hit');
  });

  it('keeps the list name once the record names itself', async () => {
    await go('/trades/812');
    titles.setDetail('NVDA #812');
    fixture.detectChanges();
    expect(el().querySelector('a.parent-link')!.textContent!.trim()).toBe('‹ Trades');
  });

  it('is one link, never a heading or a list', async () => {
    await go('/trades/812');
    expect(el().querySelectorAll('a')).toHaveLength(1);
    expect(el().querySelector('h1, h2, h3, h4, h5, h6, ol, ul, nav')).toBeNull();
  });

  it('never shrinks: only the bar title gives way (v277 §3.1)', () => {
    expect(ruleBody(CSS, ':host')).toContain('flex: none;');
    expect(ruleBody(CSS, '.parent-link')).toContain('white-space: nowrap;');
  });

  it('reads muted, turns to the text colour on hover and rings in the accent (v240: --text-faint is never text)', () => {
    expect(ruleBody(CSS, '.parent-link')).toContain('color: var(--text-muted);');
    expect(ruleBody(CSS, '.parent-link:hover')).toContain('color: var(--text);');
    expect(ruleBody(CSS, '.parent-link:focus-visible')).toContain('outline: 1px solid var(--accent);');
    expect(CSS).not.toContain('--text-faint');
  });
});
