import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { Component, provideZonelessChangeDetection } from '@angular/core';
import { NavigationCancel, NavigationEnd, NavigationStart, Router, RouterStateSnapshot, ResolveEnd, ResolveStart, provideRouter } from '@angular/router';
import { TestBed } from '@angular/core/testing';
import { NEVER, Subject, of } from 'rxjs';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { PreferencesStore } from '../stores/preferences.store';
import { SessionStore } from '../stores/session.store';
import { onEvents, routeData } from './route-metadata';
import { BACKGROUND_REFRESH_INFO, ROUTE_ENTER_MS, ROUTE_LOADING_DELAY_MS, RouteLoadingService, isBackgroundRefresh } from './route-loading.service';
import { startRoute } from './route-resolver';

@Component({ template: '' })
class StubPage {}

function routeState(label: string): RouterStateSnapshot {
  return { root: { data: {}, firstChild: { data: routeData(label, () => true), firstChild: null } } } as unknown as RouterStateSnapshot;
}

describe('RouteLoadingService', () => {
  afterEach(() => vi.useRealTimers());

  describe('entering (v253 §4)', () => {
    function setup(info?: unknown) {
      vi.useFakeTimers();
      const events = new Subject<unknown>();
      const currentNavigation = () => (info === undefined ? null : { extras: { info } });
      TestBed.configureTestingModule({ providers: [{ provide: Router, useValue: { events, currentNavigation } }] });
      const go = (id: number, url: string) => {
        events.next(new NavigationStart(id, url));
        events.next(new NavigationEnd(id, url, url));
      };
      return { go, service: TestBed.inject(RouteLoadingService) };
    }

    it('is 750ms: the 450ms entrance plus five 60ms stagger steps', () => {
      expect(ROUTE_ENTER_MS).toBe(450 + 5 * 60);
    });

    it('is pinned to the tokens: --dur-enter plus five --stagger steps (v253 §4), so a token change fails here', () => {
      const tokens = readFileSync(join(process.cwd(), 'src/styles/_tokens.scss'), 'utf8');
      const ms = (name: string) => Number(new RegExp(`--${name}:\\s*(\\d+)ms`).exec(tokens)?.[1]);
      expect(ROUTE_ENTER_MS).toBe(ms('dur-enter') + 5 * ms('stagger'));
    });

    it('is true for exactly ROUTE_ENTER_MS after a navigation to a new path', () => {
      const { go, service } = setup();
      expect(service.entering()).toBe(false);
      go(1, '/trades');
      expect(service.entering()).toBe(true);
      vi.advanceTimersByTime(ROUTE_ENTER_MS - 1);
      expect(service.entering()).toBe(true);
      vi.advanceTimersByTime(1);
      expect(service.entering()).toBe(false);
    });

    it('stays false for a query-only change, a same-URL reload and a background refresh', () => {
      const { go, service } = setup();
      go(1, '/trades');
      vi.advanceTimersByTime(ROUTE_ENTER_MS);
      go(2, '/trades?page=2');
      go(3, '/trades?page=2');
      expect(service.entering()).toBe(false);
      TestBed.resetTestingModule();
      const bg = setup(BACKGROUND_REFRESH_INFO);
      bg.go(1, '/risk');
      expect(bg.service.entering()).toBe(false);
    });

    it('restarts its window when a second route lands mid-entrance', () => {
      const { go, service } = setup();
      go(1, '/trades');
      vi.advanceTimersByTime(500);
      go(2, '/risk');
      vi.advanceTimersByTime(ROUTE_ENTER_MS - 1);
      expect(service.entering()).toBe(true);
      vi.advanceTimersByTime(1);
      expect(service.entering()).toBe(false);
    });
  });

  it('exports the background-refresh predicate, strict on its one shape', () => {
    expect(isBackgroundRefresh(BACKGROUND_REFRESH_INFO)).toBe(true);
    for (const other of [null, undefined, {}, 'backgroundRefresh', { backgroundRefresh: 'true' }, { backgroundRefresh: 1 }]) {
      expect(isBackgroundRefresh(other), JSON.stringify(other)).toBe(false);
    }
  });

  it('suppresses fast resolution and exposes slow resolution after one second', () => {
    vi.useFakeTimers();
    const events = new Subject<unknown>();
    TestBed.configureTestingModule({ providers: [{ provide: Router, useValue: { events } }] });
    const service = TestBed.inject(RouteLoadingService);
    const state = routeState('Trades');
    events.next(new ResolveStart(1, '/trades', '/trades', state));
    vi.advanceTimersByTime(999);
    expect(service.visible()).toBe(false);
    vi.advanceTimersByTime(1);
    expect(service.visible()).toBe(true);
    expect(service.label()).toBe('Loading Trades');
    events.next(new ResolveEnd(1, '/trades', '/trades', state));
    expect(service.visible()).toBe(false);
  });

  it('clears delayed progress when navigation is cancelled', () => {
    vi.useFakeTimers();
    const events = new Subject<unknown>();
    TestBed.configureTestingModule({ providers: [{ provide: Router, useValue: { events } }] });
    const service = TestBed.inject(RouteLoadingService);
    const state = routeState('Risk');
    events.next(new ResolveStart(1, '/risk', '/risk', state));
    vi.advanceTimersByTime(1000);
    events.next(new NavigationCancel(1, '/risk', 'superseded'));
    expect(service.pending()).toBe(false);
    expect(service.visible()).toBe(false);
  });

  it('never veils the page for a live background refresh, but still reports it pending', () => {
    vi.useFakeTimers();
    const events = new Subject<unknown>();
    const currentNavigation = () => ({ extras: { info: BACKGROUND_REFRESH_INFO } });
    TestBed.configureTestingModule({ providers: [{ provide: Router, useValue: { events, currentNavigation } }] });
    const service = TestBed.inject(RouteLoadingService);
    const state = routeState('Risk');
    events.next(new ResolveStart(1, '/risk', '/risk', state));
    vi.advanceTimersByTime(5000);
    expect(service.pending()).toBe(true);
    expect(service.visible()).toBe(false);
    events.next(new ResolveEnd(1, '/risk', '/risk', state));
    expect(service.pending()).toBe(false);
  });

  it('never shows the veil for a route whose data is still loading', async () => {
    vi.useFakeTimers();
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([{
          path: 'x',
          data: routeData('X', onEvents()),
          resolve: { ready: startRoute(() => NEVER) },
          component: StubPage,
        }]),
        { provide: PreferencesStore, useValue: { resolve: () => of(undefined) } },
        { provide: SessionStore, useValue: { expire: vi.fn() } },
      ],
    });
    const service = TestBed.inject(RouteLoadingService);
    const navigation = TestBed.inject(Router).navigateByUrl('/x');
    await vi.advanceTimersByTimeAsync(ROUTE_LOADING_DELAY_MS + 500);
    await navigation;
    expect(service.visible()).toBe(false);
    expect(service.pending()).toBe(false);
  });
});
