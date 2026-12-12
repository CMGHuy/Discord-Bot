import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { afterEach, describe, expect, it } from 'vitest';

import {
  MOTION_FIXED,
  MOTION_TEST_DEFAULT_KEY,
  MotionService,
  REDUCED_MOTION_QUERY,
  provideMotion,
} from './motion.service';

type Listener = (event: { matches: boolean }) => void;

/** A controllable matchMedia: the shared polyfill never evaluates a query,
 *  so a spec that needs `matches` or a change event installs this. */
function installFakeMedia(initial: boolean | null) {
  let current = initial ?? false;
  const fake = {
    queries: [] as string[],
    listeners: new Set<Listener>(),
    flip(matches: boolean) {
      current = matches;
      for (const listener of [...fake.listeners]) listener({ matches });
    },
  };
  window.matchMedia = (initial === null ? undefined : ((query: string) => {
    fake.queries.push(query);
    return {
      media: query,
      get matches() { return current; },
      onchange: null,
      addEventListener: (_type: string, fn: Listener) => fake.listeners.add(fn),
      removeEventListener: (_type: string, fn: Listener) => fake.listeners.delete(fn),
      addListener: () => undefined,
      removeListener: () => undefined,
      dispatchEvent: () => true,
    } as unknown as MediaQueryList;
  })) as typeof window.matchMedia;
  return fake;
}

const realMatchMedia = window.matchMedia;
afterEach(() => {
  window.matchMedia = realMatchMedia;
  (globalThis as Record<string, unknown>)[MOTION_TEST_DEFAULT_KEY] = false;
});

function service(...providers: unknown[]): MotionService {
  TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), ...(providers as never[])] });
  return TestBed.inject(MotionService);
}

describe('MotionService.animate (spec v253 §1.1)', () => {
  it('is false in every spec that does not ask: the global test default', () => {
    expect((globalThis as Record<string, unknown>)[MOTION_TEST_DEFAULT_KEY]).toBe(false);
    const motion = service();
    expect(TestBed.inject(MOTION_FIXED)).toBe(false);
    expect(motion.animate()).toBe(false);
  });

  it('provideMotion(true) and provideMotion(false) pin it without asking the browser', () => {
    const fake = installFakeMedia(true);
    expect(service(provideMotion(true)).animate()).toBe(true);
    TestBed.resetTestingModule();
    expect(service(provideMotion(false)).animate()).toBe(false);
    expect(fake.queries).toEqual([]);
  });

  it("'live' animates when the OS does not ask for reduced motion", () => {
    const fake = installFakeMedia(false);
    expect(service(provideMotion('live')).animate()).toBe(true);
    expect(fake.queries).toEqual([REDUCED_MOTION_QUERY]);
  });

  // Merged (v268) from "'live' stops when the OS asks for reduced motion" and "animates when
  // the browser has no matchMedia at all".
  it.each([
    { case: "'live' stops when the OS asks for reduced motion", reduced: true, expected: false },
    { case: 'animates when the browser has no matchMedia at all', reduced: null, expected: true },
  ])('$case', ({ reduced, expected }) => {
    installFakeMedia(reduced);
    expect(service(provideMotion('live')).animate()).toBe(expected);
  });

  it('follows a change of the OS setting while running, both ways', () => {
    const fake = installFakeMedia(false);
    const motion = service(provideMotion('live'));
    fake.flip(true);
    expect(motion.animate()).toBe(false);
    fake.flip(false);
    expect(motion.animate()).toBe(true);
  });

  it('stops listening when its injector is destroyed', () => {
    const fake = installFakeMedia(false);
    service(provideMotion('live'));
    expect(fake.listeners.size).toBe(1);
    TestBed.resetTestingModule();
    expect(fake.listeners.size).toBe(0);
  });

  it('ignores a non-boolean test default (a stale mode string) and follows the browser', () => {
    (globalThis as Record<string, unknown>)[MOTION_TEST_DEFAULT_KEY] = 'off';
    installFakeMedia(false);
    expect(service().animate()).toBe(true);
  });

  it('test-setup sets the same key to false', () => {
    const setup = readFileSync(join(process.cwd(), 'src/test-setup.ts'), 'utf8');
    expect(setup).toContain(`['${MOTION_TEST_DEFAULT_KEY}'] = false;`);
  });
});

describe('the Motion switch is gone from source (spec v253 Tests)', () => {
  const walk = (dir: string): string[] =>
    readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
      const path = join(dir, entry.name);
      if (entry.isDirectory()) return walk(path);
      return /\.(ts|html)$/.test(entry.name) ? [path] : [];
    });
  const root = join(process.cwd(), 'src');
  const all = walk(join(root, 'app'));
  // Specs may name the old API in their own negative regexes (V253-3's do).
  const sources = all.filter((path) => !path.endsWith('.spec.ts'));
  const specs = all.filter((path) => path.endsWith('.spec.ts') && !path.endsWith('motion.service.spec.ts'));
  const hits = (files: string[], pattern: RegExp) =>
    files.filter((path) => pattern.test(readFileSync(path, 'utf8'))).map((path) => path.slice(root.length + 1));

  const SOURCE_FORBIDDEN: [string, RegExp][] = [
    ['mode()/full()/active()/set() on the service', /\bmotion\.(mode|full|active|set)\(/],
    ['the MotionMode / MotionState types', /\bMotion(Mode|State)\b/],
    ['the stored-preference helpers', /\b(MOTION_PREF_KEY|MOTION_MODES|parseMotion|defaultMotion)\b/],
  ];
  const SPEC_FORBIDDEN: [string, RegExp][] = [
    ['a mode string passed to provideMotion', /provideMotion\('(on|off|reduced|pending)'\)/],
    ['an import of MotionMode / MotionState', /import \{[^}]*\bMotion(Mode|State)\b[^}]*\} from/],
  ];

  it('walks a real tree', () => {
    expect(sources.length).toBeGreaterThan(300);
    expect(specs.length).toBeGreaterThan(300);
  });

  for (const [what, pattern] of SOURCE_FORBIDDEN) {
    it(`no source names ${what}`, () => expect(hits(sources, pattern)).toEqual([]));
  }
  for (const [what, pattern] of SPEC_FORBIDDEN) {
    it(`no spec uses ${what}`, () => expect(hits(specs, pattern)).toEqual([]));
  }
});
