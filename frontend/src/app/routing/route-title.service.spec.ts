import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Title } from '@angular/platform-browser';
import { Router, TitleStrategy, provideRouter } from '@angular/router';
import { describe, expect, it, beforeEach } from 'vitest';

import { RouteTitleService, SubtitleTitleStrategy } from './route-title.service';

class Blank {}

describe('route title service', () => {
  let router: Router;
  let titles: RouteTitleService;

  beforeEach(async () => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([
          { path: 'dashboard', component: Blank, title: 'Dashboard',
            data: { subtitle: "What's happening right now" } },
          { path: 'system/versions', component: Blank, title: 'Versions',
            data: { subtitle: "What's deployed, and when it changed" } },
          { path: 'bare', component: Blank, title: 'Bare' },
          { path: 'trades/:id', component: Blank, title: 'Trade detail',
            data: { subtitle: 'One position, end to end' } },
        ]),
        { provide: TitleStrategy, useClass: SubtitleTitleStrategy },
      ],
    });
    router = TestBed.inject(Router);
    titles = TestBed.inject(RouteTitleService);
  });

  it('publishes the active route title and subtitle', async () => {
    await router.navigateByUrl('/dashboard');
    expect(titles.title()).toBe('Dashboard');
    expect(titles.subtitle()).toBe("What's happening right now");
  });

  it('updates both on navigation', async () => {
    await router.navigateByUrl('/dashboard');
    await router.navigateByUrl('/system/versions');
    expect(titles.title()).toBe('Versions');
    expect(titles.subtitle()).toBe("What's deployed, and when it changed");
  });

  it('clears the subtitle on a route that has none, rather than keeping the last', async () => {
    await router.navigateByUrl('/dashboard');
    await router.navigateByUrl('/bare');
    expect(titles.title()).toBe('Bare');
    expect(titles.subtitle()).toBeNull();
  });

  describe('the breadcrumb detail segment (v195 Phase 3)', () => {
    it('starts empty', async () => {
      await router.navigateByUrl('/trades/812');
      expect(titles.detail()).toBeNull();
    });

    it('publishes what a detail route sets, and stores an empty string as none', async () => {
      await router.navigateByUrl('/trades/812');
      titles.setDetail('NVDA #812');
      expect(titles.detail()).toBe('NVDA #812');
      titles.setDetail('');
      expect(titles.detail()).toBeNull();
    });

    // Merged (v268) from "clears it on a move to another page" and "clears it on a move to
    // another record of the same route". The second: /trades/812 -> /trades/813, the old
    // ticker must not label the new trade while its data loads.
    it.each([
      { case: 'page', target: '/dashboard' },
      { case: 'record of the same route', target: '/trades/813' },
    ])('clears it on a move to another $case', async ({ target }) => {
      await router.navigateByUrl('/trades/812');
      titles.setDetail('NVDA #812');
      await router.navigateByUrl(target);
      expect(titles.detail()).toBeNull();
    });

    it('keeps it across a query-only navigation on the same page', async () => {
      // A tab switch (?tab=...) re-runs the title strategy; the page, and so
      // its detail, did not change.
      await router.navigateByUrl('/trades/812');
      titles.setDetail('NVDA #812');
      await router.navigateByUrl('/trades/812?tab=plan');
      expect(titles.title()).toBe('Trade detail');
      expect(titles.detail()).toBe('NVDA #812');
    });

    it('clears it on a direct set() that names no path', () => {
      titles.setDetail('NVDA #812');
      titles.set('Somewhere', null);
      expect(titles.detail()).toBeNull();
    });
  });

  describe('the heading (v277 §3.1, correction 1)', () => {
    it('is the route title while no detail is set', async () => {
      await router.navigateByUrl('/trades/812');
      expect(titles.heading()).toBe('Trade detail');
    });

    it('is the detail once a page sets one, and the title again when it clears', async () => {
      await router.navigateByUrl('/trades/812');
      titles.setDetail('NVDA #812');
      expect(titles.heading()).toBe('NVDA #812');
      titles.setDetail('');
      expect(titles.heading()).toBe('Trade detail');
    });

    it('falls back to the route title on a move to another page', async () => {
      await router.navigateByUrl('/trades/812');
      titles.setDetail('NVDA #812');
      await router.navigateByUrl('/dashboard');
      expect(titles.heading()).toBe('Dashboard');
    });
  });

  describe('document.title follows the heading (v277 correction 1)', () => {
    const tabTitle = (): string => TestBed.inject(Title).getTitle();

    it('takes the route title on navigation', async () => {
      await router.navigateByUrl('/dashboard');
      expect(tabTitle()).toBe('Dashboard');
    });

    it('takes the detail a page sets after the router updated the title', async () => {
      await router.navigateByUrl('/trades/812');
      titles.setDetail('NVDA #812');
      TestBed.tick();
      expect(tabTitle()).toBe('NVDA #812');
    });

    it('keeps the detail across a query-only navigation', async () => {
      await router.navigateByUrl('/trades/812');
      titles.setDetail('NVDA #812');
      TestBed.tick();
      await router.navigateByUrl('/trades/812?tab=plan');
      TestBed.tick();
      expect(tabTitle()).toBe('NVDA #812');
    });

    it('goes back to the route title on a move to another record', async () => {
      await router.navigateByUrl('/trades/812');
      titles.setDetail('NVDA #812');
      TestBed.tick();
      await router.navigateByUrl('/trades/813');
      TestBed.tick();
      expect(tabTitle()).toBe('Trade detail');
    });

    it('leaves the last title in place for an empty heading', async () => {
      await router.navigateByUrl('/dashboard');
      titles.set('', null);
      TestBed.tick();
      expect(tabTitle()).toBe('Dashboard');
    });
  });
});
