import { DOCUMENT } from '@angular/common';
import { Injectable, InjectionToken, Signal, inject, signal } from '@angular/core';

/**
 * The two looks of the admin UI: Trading desk (the bare :root) and Dark blue
 * (Navy), specs v225 and v277. _tokens.scss owns what `data-theme="navy"`
 * means; this file only decides which one is on, and writes
 * `data-theme="desk"` for Trading desk.
 *
 * It is a per-BROWSER preference kept in localStorage, not `PreferencesStore`:
 * the partner chose per browser, and index.html's pre-paint script must read it
 * before the bundle parses (`PreferencesStore` loads over HTTP after the shell
 * boots). The plan v21 rule "shell preferences go through PreferencesStore" is
 * about account-level settings and does not cover this one.
 *
 * Trading desk is the default since v277 (spec
 * 2026-12-16-v277-trading-desk-design-system-design.md §1.1): only the exact
 * stored string `navy` is Dark blue. A stored `graphite` (the retired Black),
 * a missing, junk or unreadable value is Trading desk, and no stored value is
 * rewritten until the user chooses. index.html's pre-paint script applies the
 * same rule.
 */
export type Theme = 'desk' | 'navy';

export const THEME_PREF_KEY = 'ui.theme';

/** The two calls the service needs; a spec swaps it for an in-memory map. */
export interface ThemeStorage {
  get(key: string): string | null;
  set(key: string, value: string): void;
}

function localStorageTheme(): ThemeStorage {
  return {
    get(key: string): string | null {
      try { return globalThis.localStorage?.getItem(key) ?? null; } catch { return null; }
    },
    set(key: string, value: string): void {
      try { globalThis.localStorage?.setItem(key, value); } catch { /* Private mode or a full quota: the choice lasts this session. */ }
    },
  };
}

export const THEME_STORAGE = new InjectionToken<ThemeStorage>('THEME_STORAGE', { providedIn: 'root', factory: localStorageTheme });

/** Dark blue only for the exact stored string `navy`; everything else, a throwing storage included, is Trading desk (v277). */
export function readTheme(storage: ThemeStorage): Theme {
  try { return storage.get(THEME_PREF_KEY) === 'navy' ? 'navy' : 'desk'; } catch { return 'desk'; }
}

@Injectable({ providedIn: 'root' })
export class ThemeService {
  private readonly storage = inject(THEME_STORAGE);
  private readonly root = inject(DOCUMENT).documentElement;
  private readonly current = signal<Theme>(readTheme(this.storage));
  readonly theme: Signal<Theme> = this.current.asReadonly();

  constructor() { this.apply(); }

  set(theme: Theme): void {
    this.current.set(theme);
    try { this.storage.set(THEME_PREF_KEY, theme); } catch { /* A custom store may throw; the attribute still switches below. */ }
    this.apply();
  }

  toggle(): void {
    this.set(this.current() === 'navy' ? 'desk' : 'navy');
  }

  private apply(): void {
    this.root.dataset['theme'] = this.current();
    // The browser chrome follows --bg. Read back, never a literal: the colour
    // gate (primitives.spec.ts) allows no hex in a .ts file.
    const bg = getComputedStyle(this.root).getPropertyValue('--bg').trim();
    const meta = this.root.ownerDocument.querySelector<HTMLMetaElement>('meta[name="theme-color"]');
    if (meta && bg) meta.content = bg;
  }
}
