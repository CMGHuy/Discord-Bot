import { Signal, computed, linkedSignal, signal } from '@angular/core';

import type { DrawerStepper } from './layout';

/**
 * The selection a list and its detail share (spec v254 §1.1). A page makes
 * one over its rows' ids; the table highlights `selected`, the detail shows
 * it, the drawer's ‹ › and the split view's ↑/↓ move it.
 *
 * A selected id that drops out of `ids` (filtered, closed, refreshed away)
 * stays selected and reads as `vanished` (§1.4): the detail says so, and
 * stepping carries on from the last index the id was seen at. If the id
 * comes back, `vanished` clears by itself (index Handoff 13).
 */
export class SelectionModel {
  readonly selected = signal<string | null>(null);

  /** Where the selected id is, or was when it was last seen; -1 when never seen. */
  private readonly lastIndex = linkedSignal<{ ids: readonly string[]; id: string | null }, number>({
    source: () => ({ ids: this.ids(), id: this.selected() }),
    computation: ({ ids, id }, previous) => {
      const index = id === null ? -1 : ids.indexOf(id);
      if (index >= 0 || id === null) return index;
      return previous !== undefined && previous.source.id === id ? previous.value : -1;
    },
  });

  readonly vanished = computed(() => {
    const id = this.selected();
    this.lastIndex(); // keeps the remembered index current for a consumer that reads only this
    return id !== null && !this.ids().includes(id);
  });
  private readonly nextIndex = computed(() => (this.vanished() ? this.lastIndex() : this.lastIndex() + 1));
  private readonly prevIndex = computed(() =>
    this.vanished() ? Math.min(this.lastIndex(), this.ids().length) - 1 : this.lastIndex() - 1);

  readonly hasNext = computed(() => this.inRange(this.nextIndex()));
  readonly hasPrev = computed(() => this.inRange(this.prevIndex()));
  readonly stepper = computed<DrawerStepper>(() => ({ hasPrev: this.hasPrev(), hasNext: this.hasNext() }));

  constructor(readonly ids: Signal<readonly string[]>) {}

  select(id: string): void {
    this.selected.set(id);
    this.lastIndex(); // read now, so a later vanish remembers this index
  }

  next(): void {
    if (this.hasNext()) this.select(this.ids()[this.nextIndex()]);
  }

  prev(): void {
    if (this.hasPrev()) this.select(this.ids()[this.prevIndex()]);
  }

  clear(): void {
    this.selected.set(null);
  }

  private inRange(index: number): boolean {
    return this.selected() !== null && this.lastIndex() >= 0 && index >= 0 && index < this.ids().length;
  }
}
