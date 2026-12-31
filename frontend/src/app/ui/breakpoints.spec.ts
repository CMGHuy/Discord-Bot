import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { afterEach, describe, expect, it } from 'vitest';

import { BREAKPOINTS, FINE_POINTER_QUERY, LISTBOX_SELECT_QUERY, ViewportService, viewportFor } from './breakpoints';

/* SR23. The arithmetic is tested at the boundaries and only at the
 * boundaries, because that is the only place it can be wrong: an off-by-one
 * here is invisible until someone resizes to exactly 1024 and a layout picks
 * the wrong branch. */

describe('viewportFor', () => {
  it.each([
    [0, 'xs'],
    [639, 'xs'],
    [640, 'sm'],
    [1023, 'sm'],
    [1024, 'md'],
    [1439, 'md'],
    [1440, 'lg'],
    [1919, 'lg'],
    [1920, 'xl'],
    [3840, 'xl'],
  ])('%ipx is %s', (width, expected) => {
    expect(viewportFor(width)).toBe(expected);
  });

  it('treats each breakpoint as a floor, not a ceiling', () => {
    // min-width semantics: a breakpoint's value is the first width that
    // BELONGS to it. Reading them as ceilings shifts every range by one.
    for (const [name, value] of Object.entries(BREAKPOINTS)) {
      expect(viewportFor(value)).toBe(name);
      expect(viewportFor(value - 1)).not.toBe(name);
    }
  });

  it('publishes the four documented values', () => {
    expect(BREAKPOINTS).toEqual({ sm: 640, md: 1024, lg: 1440, xl: 1920 });
  });
});

// --- SR21: how the automatic state and the explicit toggle compose --------

describe('sidebar state', () => {
  // The rule from spec v18 Decision 8, expressed as the pure function the
  // shell computes with: the viewport FORCES the rail below md, and the
  // user's toggle wins only within a breakpoint. Crossing one re-applies the
  // automatic state, which is why the stored value is a preference rather
  // than the answer.
  const railed = (width: number, userCollapsed: boolean | null) =>
    ['xs', 'sm'].includes(viewportFor(width)) || (userCollapsed ?? false);

  // Merged (v268) from "is expanded by default on a wide screen", "honours an explicit
  // collapse on a wide screen", "restores the user choice when the window widens again"
  // and "treats the phone range as narrow too".
  it.each([
    { case: 'is expanded by default on a wide screen', width: 1440, userCollapsed: null, expected: false },
    { case: 'honours an explicit collapse on a wide screen', width: 1440, userCollapsed: true, expected: true },
    { case: 'restores the user choice when the window widens again', width: 1024, userCollapsed: false, expected: false },
    { case: 'treats the phone range as narrow too', width: 500, userCollapsed: false, expected: true },
  ])('railed: $case', ({ width, userCollapsed, expected }) => {
    expect(railed(width, userCollapsed)).toBe(expected);
  });

  it('forces the rail below md whatever the user chose', () => {
    // The preference is not lost -- it simply cannot win here. There is not
    // room for the labels, and letting the stored value through would push
    // the workspace off the screen.
    expect(railed(1023, false)).toBe(true);
    expect(railed(900, false)).toBe(true);
  });
});

describe('ViewportService.finePointer (v254 §1.2, §3)', () => {
  type Listener = (event: { matches: boolean }) => void;
  const original = window.matchMedia;
  let listeners: Map<string, Listener>;

  function fakeMatchMedia(fine: boolean, listbox = false): void {
    listeners = new Map();
    window.matchMedia = ((query: string) => ({
      matches: query === FINE_POINTER_QUERY ? fine : query === LISTBOX_SELECT_QUERY ? listbox : false,
      media: query,
      addEventListener: (_type: string, listener: Listener) => listeners.set(query, listener),
      removeEventListener: () => undefined,
    })) as unknown as typeof window.matchMedia;
  }

  function service(): ViewportService {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    return TestBed.inject(ViewportService);
  }

  afterEach(() => {
    window.matchMedia = original;
    TestBed.resetTestingModule();
  });

  it('asks the OS for (pointer: fine)', () => {
    expect(FINE_POINTER_QUERY).toBe('(pointer: fine)');
  });

  it('is false where matchMedia is missing, as in jsdom', () => {
    (window as { matchMedia?: unknown }).matchMedia = undefined;
    expect(service().finePointer()).toBe(false);
  });

  // Merged (v268) from "reads the query at start: true on a mouse" and "reads the query at
  // start: false on touch".
  it.each([
    { case: 'true on a mouse', fine: true },
    { case: 'false on touch', fine: false },
  ])('reads the query at start: $case', ({ fine }) => {
    fakeMatchMedia(fine);
    expect(service().finePointer()).toBe(fine);
  });

  it('follows the query when the pointer changes (a tablet docks a mouse, then undocks)', () => {
    fakeMatchMedia(false);
    const viewport = service();
    listeners.get(FINE_POINTER_QUERY)!({ matches: true });
    expect(viewport.finePointer()).toBe(true);
    listeners.get(FINE_POINTER_QUERY)!({ matches: false });
    expect(viewport.finePointer()).toBe(false);
  });

  it('keeps the four width listeners, one pointer listener and one select-mode listener', () => {
    fakeMatchMedia(true);
    service();
    expect([...listeners.keys()]).toEqual([
      ...Object.values(BREAKPOINTS).map((value) => `(min-width: ${value}px)`),
      FINE_POINTER_QUERY,
      LISTBOX_SELECT_QUERY,
    ]);
  });
});

/* v277 §2.2, correction 3: one signal decides sb-select's mode -- the
 * listbox on a fine pointer at 1024px and wider, the native select
 * everywhere else. finePointer keeps its own meaning. */
describe('ViewportService.listboxSelect (v277 §2.2)', () => {
  type Listener = (event: { matches: boolean }) => void;
  const original = window.matchMedia;
  let listeners: Map<string, Listener>;

  function fakeMatchMedia(matches: Record<string, boolean>): void {
    listeners = new Map();
    window.matchMedia = ((query: string) => ({
      matches: matches[query] ?? false,
      media: query,
      addEventListener: (_type: string, listener: Listener) => listeners.set(query, listener),
      removeEventListener: () => undefined,
    })) as unknown as typeof window.matchMedia;
  }

  function service(): ViewportService {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    return TestBed.inject(ViewportService);
  }

  afterEach(() => {
    window.matchMedia = original;
    TestBed.resetTestingModule();
  });

  it('asks for a fine pointer at the md floor and wider', () => {
    expect(LISTBOX_SELECT_QUERY).toBe('(pointer: fine) and (min-width: 1024px)');
    expect(LISTBOX_SELECT_QUERY).toContain(`(min-width: ${BREAKPOINTS.md}px)`);
    expect(LISTBOX_SELECT_QUERY.startsWith(FINE_POINTER_QUERY)).toBe(true);
  });

  it('is false where matchMedia is missing, as in jsdom', () => {
    (window as { matchMedia?: unknown }).matchMedia = undefined;
    expect(service().listboxSelect()).toBe(false);
  });

  it.each([
    { case: 'a mouse on a wide screen', fine: true, listbox: true, expected: true },
    { case: 'a mouse below 1024px', fine: true, listbox: false, expected: false },
    { case: 'touch on a wide screen', fine: false, listbox: false, expected: false },
  ])('reads the query at start: $case', ({ fine, listbox, expected }) => {
    fakeMatchMedia({ [FINE_POINTER_QUERY]: fine, [LISTBOX_SELECT_QUERY]: listbox });
    const viewport = service();
    expect(viewport.listboxSelect()).toBe(expected);
    expect(viewport.finePointer()).toBe(fine);
  });

  it('follows the query when the window crosses 1024px or the pointer changes', () => {
    fakeMatchMedia({ [FINE_POINTER_QUERY]: true, [LISTBOX_SELECT_QUERY]: true });
    const viewport = service();
    listeners.get(LISTBOX_SELECT_QUERY)!({ matches: false });
    expect(viewport.listboxSelect()).toBe(false);
    expect(viewport.finePointer()).toBe(true);
    listeners.get(LISTBOX_SELECT_QUERY)!({ matches: true });
    expect(viewport.listboxSelect()).toBe(true);
  });
});
