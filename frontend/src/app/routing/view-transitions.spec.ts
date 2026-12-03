import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { TestBed } from '@angular/core/testing';
import { Router, type ActivatedRouteSnapshot, type ViewTransitionInfo } from '@angular/router';
import { describe, expect, it, vi } from 'vitest';

import { BACKGROUND_REFRESH_INFO } from './route-loading.service';
import { onViewTransitionCreated, routePath, skipsTransition } from './view-transitions';

/** A root snapshot whose primary chain renders `levels` ('' = the root's empty url). */
const tree = (...levels: string[]) => levels.reduceRight<unknown>(
  (child, path) => ({ url: path ? path.split('/').map((p) => ({ path: p })) : [], firstChild: child }), null,
) as ActivatedRouteSnapshot;

function fire(from: ActivatedRouteSnapshot, to: ActivatedRouteSnapshot, info?: unknown) {
  TestBed.resetTestingModule();
  const skipTransition = vi.fn();
  const currentNavigation = () => (info === undefined ? null : { extras: { info } });
  TestBed.configureTestingModule({ providers: [{ provide: Router, useValue: { currentNavigation } }] });
  TestBed.runInInjectionContext(() =>
    onViewTransitionCreated({ transition: { skipTransition }, from, to } as unknown as ViewTransitionInfo));
  return skipTransition;
}

describe('view transitions (v253 §4, D5)', () => {
  it('reads the primary chain as one path; "/" for the bare root and null', () => {
    expect(routePath(tree('', 'trades', 'T-1'))).toBe('/trades/T-1');
    expect(routePath(tree('', 'analytics/overview'))).toBe('/analytics/overview');
    expect(routePath(tree(''))).toBe('/');
    expect(routePath(null)).toBe('/');
  });

  it('skips a background refresh and a same-path navigation, never a route change', () => {
    expect(skipsTransition('/risk', '/trades', BACKGROUND_REFRESH_INFO)).toBe(true);
    expect(skipsTransition('/trades', '/trades', undefined)).toBe(true);
    expect(skipsTransition('/dashboard', '/trades', undefined)).toBe(false);
    expect(skipsTransition('/dashboard', '/trades', { backgroundRefresh: 'true' })).toBe(false);
  });

  it('calls skipTransition only when the hook should skip', () => {
    expect(fire(tree('', 'dashboard'), tree('', 'trades'))).not.toHaveBeenCalled();
    expect(fire(tree('', 'trades'), tree('', 'trades'))).toHaveBeenCalledTimes(1);
    expect(fire(tree('', 'risk'), tree('', 'trades'), BACKGROUND_REFRESH_INFO)).toHaveBeenCalledTimes(1);
  });

  it('is wired into the router, first paint left alone (source text)', () => {
    const config = readFileSync(join(process.cwd(), 'src/app/app.config.ts'), 'utf8');
    expect(config).toContain('withViewTransitions({ skipInitialTransition: true, onViewTransitionCreated })');
    expect(config).toContain("withRouterConfig({ onSameUrlNavigation: 'reload' })");
  });
});
