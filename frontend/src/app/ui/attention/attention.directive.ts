import { DestroyRef, Directive, ElementRef, Injector, afterNextRender, computed, effect, inject, input, untracked } from '@angular/core';

import { AttentionCue, AttentionKind, CHIP_TEXT, PERSISTENT_KINDS, seenKey } from './attention';
import { AttentionService } from './attention.service';

/** 3 x --dur-glow plus slack, for a halo whose animationend never comes. */
export const HALO_MS = 5000;
const REST: Partial<Record<AttentionKind, string>> = { new: 'att-dot', near: 'att-edge', stale: 'att-stale' };
const restOf = (kind: AttentionKind) => REST[kind] ?? 'att-ring';
const same = (a: AttentionCue | null, b: AttentionCue | null) => a?.kind === b?.kind && a?.id === b?.id && a?.chip === b?.chip;

/** Spec v253 §2.2: classes, chip and halo for every cue; no component writes glow CSS. */
@Directive({ selector: '[sbAttention]' })
export class SbAttention {
  readonly sbAttention = input<AttentionCue | null, AttentionCue | null | ''>(null, { transform: (v) => v || null });
  readonly kind = input<AttentionKind | null>(null);

  private readonly host = inject(ElementRef<HTMLElement>).nativeElement as HTMLElement;
  private readonly attention = inject(AttentionService);
  private readonly injector = inject(Injector);
  private readonly cue = computed<AttentionCue | null>(() => {
    const kind = this.kind();
    return this.sbAttention() ?? (kind ? { kind, id: '', chip: CHIP_TEXT[kind], announce: null, assertive: false } : null);
  });
  private shown: AttentionCue | null = null;
  private chip: HTMLElement | null = null;
  private observer: IntersectionObserver | null = null;
  private cells: MutationObserver | null = null;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private haloing = false;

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
    this.host.classList.add('att', `att-${next.kind}`, restOf(next.kind));
    this.attention.announce(next);
    this.chip = this.host.ownerDocument.createElement('span');
    this.chip.className = 'att-chip';
    this.chip.textContent = next.chip;
    this.placeChip();
    if (PERSISTENT_KINDS.has(next.kind) && next.id && !this.attention.hasHaloed(next)) this.watch(next);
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

  /** Viewport only; no IntersectionObserver counts as visible. */
  private watch(cue: AttentionCue): void {
    const request = () => this.attention.requestHalo(cue, () => this.startHalo());
    if (typeof IntersectionObserver === 'undefined') return request();
    const key = seenKey(cue);
    this.observer = new IntersectionObserver((entries) => {
      const visible = entries[entries.length - 1].isIntersecting;
      this.attention.setOffscreen(key, visible || this.haloing ? null : this.host);
      if (visible) request();
      else if (!this.haloing) this.attention.releaseHalo(seenKey(cue), false);
    });
    this.observer.observe(this.host);
  }

  private startHalo(): void {
    this.haloing = true;
    this.host.classList.add('att-halo');
    this.host.addEventListener('animationend', this.onEnd);
    this.timer = setTimeout(() => this.endHalo(), HALO_MS);
  }

  private readonly onEnd = (event: Event) => {
    const target = event.target as Element | null;
    if (target?.closest('.att') !== this.host) return;
    if ((event as AnimationEvent).animationName?.startsWith('sb-att-halo')) this.endHalo();
  };

  private endHalo(): void {
    if (!this.haloing || !this.shown) return;
    this.haloing = false;
    this.host.classList.remove('att-halo');
    this.stopHalo();
    this.observer?.disconnect();
    this.observer = null;
    this.attention.releaseHalo(seenKey(this.shown), true);
  }

  private stopHalo(): void {
    clearTimeout(this.timer);
    this.host.removeEventListener('animationend', this.onEnd);
  }

  /** Final state on any change or removal (spec §4). */
  private clear(): void {
    const old = this.shown;
    if (old) {
      this.attention.setOffscreen(seenKey(old), null);
      this.host.classList.remove('att', `att-${old.kind}`, restOf(old.kind), 'att-halo');
      this.attention.releaseHalo(seenKey(old), this.haloing);
    }
    this.chip?.remove();
    this.observer?.disconnect();
    this.cells?.disconnect();
    this.cells = null;
    this.stopHalo();
    this.chip = null;
    this.observer = null;
    this.haloing = false;
    this.shown = null;
  }
}
