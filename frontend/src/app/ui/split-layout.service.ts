import { Injectable, computed, signal } from '@angular/core';

/**
 * Who needs the live column folded (spec v254 §1.2): a split detail open at
 * 1440-1919 claims it; the shell folds the column to its 56px strip while any
 * claim stands (V254-14). Owners, not a counter, so a double claim or a stray
 * release can never leave the column stuck.
 */
@Injectable({ providedIn: 'root' })
export class SplitLayoutService {
  private readonly owners = signal<ReadonlySet<object>>(new Set());
  readonly foldLive = computed(() => this.owners().size > 0);

  claim(owner: object): void {
    if (!this.owners().has(owner)) this.owners.update((set) => new Set([...set, owner]));
  }

  release(owner: object): void {
    if (this.owners().has(owner)) this.owners.update((set) => new Set([...set].filter((o) => o !== owner)));
  }
}
