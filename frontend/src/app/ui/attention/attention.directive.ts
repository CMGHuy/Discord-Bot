import {
  ComponentRef, DestroyRef, Directive, ElementRef, EnvironmentInjector, Injector, afterNextRender, computed, createComponent,
  effect, inject, input, untracked,
} from '@angular/core';

import { Icon } from '../icon';
import { AttentionCue, AttentionKind, CUE_LABEL, PERSISTENT_KINDS, seenKey } from './attention';
import { AttentionService } from './attention.service';

/** v277 §2.6: near stop and an old price read --warn, so their label leads with the warning glyph (release 1's rule). */
const WARNED: ReadonlySet<AttentionKind> = new Set<AttentionKind>(['near', 'stale']);
const same = (a: AttentionCue | null, b: AttentionCue | null) => a?.kind === b?.kind && a?.id === b?.id && a?.chip === b?.chip;

/** Spec v253 §2.1, v277 §2.6: classes and label for every cue, all steady; no component writes cue CSS. */
@Directive({ selector: '[sbAttention]' })
export class SbAttention {
  readonly sbAttention = input<AttentionCue | null, AttentionCue | null | ''>(null, { transform: (v) => v || null });
  readonly kind = input<AttentionKind | null>(null);

  private readonly host = inject(ElementRef<HTMLElement>).nativeElement as HTMLElement;
  private readonly attention = inject(AttentionService);
  private readonly injector = inject(Injector);
  private readonly env = inject(EnvironmentInjector);
  private glyph: ComponentRef<Icon> | null = null;
  private readonly cue = computed<AttentionCue | null>(() => {
    const kind = this.kind();
    return this.sbAttention() ?? (kind ? { kind, id: '', chip: CUE_LABEL[kind], announce: null, assertive: false } : null);
  });
  private shown: AttentionCue | null = null;
  private chip: HTMLElement | null = null;
  private observer: IntersectionObserver | null = null;
  private cells: MutationObserver | null = null;

  constructor() {
    effect(() => {
      const next = this.cue();
      untracked(() => this.show(next));
    });
    inject(DestroyRef).onDestroy(() => this.clear());
  }

  private show(next: AttentionCue | null): void {
    if (same(this.shown, next)) return;
    this.clear();
    if (!next) return;
    this.shown = next;
    this.host.classList.add('att', `att-${next.kind}`);
    this.attention.announce(next);
    this.chip = this.host.ownerDocument.createElement('span');
    this.chip.className = 'att-chip';
    if (WARNED.has(next.kind)) this.chip.append(this.warningGlyph());
    this.chip.append(next.chip);
    this.placeChip();
    if (PERSISTENT_KINDS.has(next.kind) && next.id && !this.attention.hasNoticed(next)) this.watch(next);
  }

  /** A row's chip goes in its `[data-att-chip]` cell (a table's identity column), else its first cell.
   *  A row's cells, or their `data-att-chip` mark, can land after this effect: it places now and once
   *  more after the next render, and a row still without a cell waits for its first child. */
  private placeChip(retry = false): void {
    const chip = this.chip;
    if (!chip) return;
    const isRow = this.host.tagName === 'TR';
    const cell = isRow
      ? this.host.querySelector(':scope > [data-att-chip]') ?? this.host.querySelector(':scope > td, :scope > th')
      : this.host;
    cell?.appendChild(chip);
    if (!isRow) return;
    if (!retry) afterNextRender(() => { if (this.chip === chip) this.placeChip(true); }, { injector: this.injector });
    else if (!cell) this.awaitCells(chip);
  }

  private awaitCells(chip: HTMLElement): void {
    this.cells?.disconnect();
    this.cells = new MutationObserver(() => {
      if (this.chip !== chip || !this.host.querySelector(':scope > td, :scope > th')) return;
      this.cells?.disconnect();
      this.cells = null;
      this.placeChip(true);
    });
    this.cells.observe(this.host, { childList: true });
  }

  /** The release-1 glyph, `<sb-icon class="glyph" name="risk" title="" />`, made by hand: the label is built outside a template. */
  private warningGlyph(): HTMLElement {
    const host = this.host.ownerDocument.createElement('sb-icon');
    const ref = createComponent(Icon, { environmentInjector: this.env, hostElement: host });
    ref.setInput('name', 'risk');
    ref.setInput('title', '');
    ref.changeDetectorRef.detectChanges();
    host.classList.add('glyph');
    this.glyph = ref;
    return host;
  }

  /** v277 §2.6: an unseen event's row counts as off screen ("N new ↓") until it has been in view once.
   *  No IntersectionObserver counts as in view. */
  private watch(cue: AttentionCue): void {
    const key = seenKey(cue);
    if (typeof IntersectionObserver === 'undefined') return this.attention.notice(key);
    this.observer = new IntersectionObserver((entries) => {
      if (this.observer === null) return;
      const visible = entries[entries.length - 1].isIntersecting;
      this.attention.setOffscreen(key, visible ? null : this.host);
      if (!visible) return;
      this.attention.notice(key);
      this.observer.disconnect();
      this.observer = null;
    });
    this.observer.observe(this.host);
  }

  /** Final state on any change or removal (spec §4). */
  private clear(): void {
    const old = this.shown;
    if (old) {
      this.attention.setOffscreen(seenKey(old), null);
      this.host.classList.remove('att', `att-${old.kind}`);
    }
    this.glyph?.destroy();
    this.glyph = null;
    this.chip?.remove();
    this.observer?.disconnect();
    this.cells?.disconnect();
    this.cells = null;
    this.chip = null;
    this.observer = null;
    this.shown = null;
  }
}
