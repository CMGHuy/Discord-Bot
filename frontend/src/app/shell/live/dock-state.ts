import { Injectable, computed, effect, inject, signal, untracked } from '@angular/core';
import { takeUntilDestroyed, toSignal } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router } from '@angular/router';
import { filter, map } from 'rxjs';

import { PreferencesStore } from '../../stores/preferences.store';
import { ViewportService } from '../../ui/breakpoints';
import { SplitLayoutService } from '../../ui/split-layout.service';
import { destinationFor } from '../nav';
import { dockDefaultOpen, readDockOpen, writeDockOpen } from './live-state';

/**
 * Where the Live dock is and whether it is open -- v203 (spec v202 §4, D4).
 * Keyed by the destination (`/trades`), never a section or an old path, so
 * a redirect or a tab change cannot fork the choice. Stored only through
 * PreferencesStore (server-side, no browser storage). Before the read, or
 * after a failed one, the per-page default applies. Below 1024 px the dock
 * never docks; it opens as a sheet.
 */
/** A router URL without its query string and fragment. */
export function pathOf(url: string): string {
  return url.split(/[?#]/, 1)[0];
}

@Injectable({ providedIn: 'root' })
export class DockState {
  private readonly router = inject(Router);
  private readonly preferences = inject(PreferencesStore);
  private readonly viewport = inject(ViewportService);
  private readonly url = toSignal(
    this.router.events.pipe(filter((event) => event instanceof NavigationEnd), map(() => this.router.url)),
    { initialValue: this.router.url },
  );
  private readonly sheet = signal(false);
  private readonly split = inject(SplitLayoutService);

  readonly destination = computed(() => destinationFor(this.url()));
  readonly docked = computed(() => !this.viewport.isNarrow());
  readonly open = computed(() => {
    const destination = this.destination();
    const fallback = dockDefaultOpen(destination);
    if (destination === null || !this.preferences.isLoaded()) return fallback;
    return readDockOpen(this.preferences.values(), destination, fallback);
  });
  readonly sheetOpen = this.sheet.asReadonly();
  /**
   * v254 §1.2: at 1440–1919 an open split detail folds the docked column to
   * its 56px strip. Read in this order: the short-circuit leaves the
   * viewport unread until a detail claims the fold. Never touches the
   * per-page open preference.
   */
  readonly folded = computed(() => this.docked() && this.split.foldLive() && this.viewport.viewport() === 'lg');
  /** The folded column opened as an overlay sheet from the right (the strip's tap). */
  readonly foldSheetOpen = signal(false);

  constructor() {
    // Close on leaving the page, not on every NavigationEnd: RouteRefreshService
    // re-navigates to the same URL on each background data refresh, and a
    // store may merge query params, which shut a sheet the user had just
    // opened (layout audit, 2026-11-06: sheet-not-opened on slow tabs).
    let path = pathOf(this.router.url);
    this.router.events
      .pipe(filter((event) => event instanceof NavigationEnd), takeUntilDestroyed())
      .subscribe((event) => {
        const next = pathOf(event.urlAfterRedirects);
        if (next !== path) this.sheet.set(false);
        path = next;
      });
    effect(() => {
      if (this.docked()) untracked(() => this.sheet.set(false));
    });
    // Closing the detail restores the column (§1.2), so its sheet goes too.
    effect(() => {
      if (!this.folded()) untracked(() => this.foldSheetOpen.set(false));
    });
  }

  /** Flips the current destination's choice; off the nav model it writes nothing. */
  toggle(): void {
    const destination = this.destination();
    if (destination === null) return;
    const next = !this.open();
    this.preferences.update((prefs) => writeDockOpen(prefs, destination, next));
  }

  /** What an alarm or a strip tap asks for: the docked dock open, the
   *  folded column's sheet, or the narrow sheet. */
  reveal(): void {
    if (!this.docked()) {
      this.openSheet();
      return;
    }
    if (this.folded()) {
      this.foldSheetOpen.set(true);
      return;
    }
    if (!this.open()) this.toggle();
  }

  openSheet(): void {
    this.sheet.set(true);
  }

  closeSheet(): void {
    this.sheet.set(false);
    this.foldSheetOpen.set(false);
  }
}
