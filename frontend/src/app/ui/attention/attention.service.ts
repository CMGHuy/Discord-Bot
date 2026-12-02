import { DOCUMENT } from '@angular/common';
import { DestroyRef, Injectable, InjectionToken, Signal, computed, inject, signal } from '@angular/core';

import { ATTENTION_PRIORITY, AttentionCue, PERSISTENT_KINDS, seenKey } from './attention';
import { HaloQueue } from './halo-queue';

export const SEEN_STORE_KEY = 'sb.attention.seen';
export const SEEN_LIMIT = 500;
export type SeenStorage = Pick<Storage, 'getItem' | 'setItem'>;

function browserStorage(): SeenStorage | null {
  try { return globalThis.localStorage ?? null; } catch { return null; }
}
export const ATTENTION_STORAGE = new InjectionToken<SeenStorage | null>('ATTENTION_STORAGE', { providedIn: 'root', factory: browserStorage });

export function parseSeen(raw: string | null): string[] {
  if (raw === null) return [];
  try {
    const value: unknown = JSON.parse(raw);
    return Array.isArray(value) ? value.filter((key): key is string => typeof key === 'string') : [];
  } catch {
    return [];
  }
}

/** Oldest first; a re-seen key moves to the end. */
export function pruneSeen(keys: readonly string[], adds: readonly string[]): string[] {
  const fresh = new Set(adds);
  return [...keys.filter((key) => !fresh.has(key)), ...fresh].slice(-SEEN_LIMIT);
}

/**
 * Spec v253 §2.2: what this browser has opened. Per browser by design --
 * localStorage, not PreferencesStore (Handoff 15). Written on open, never on
 * render; every access guarded. First run = key absent when the service
 * starts (Handoff 16, the V253-11 note).
 */
@Injectable({ providedIn: 'root' })
export class AttentionService {
  private readonly storage = inject(ATTENTION_STORAGE);
  private readonly keys = signal<readonly string[]>([]);
  private usable: boolean;
  private readonly firstRun: boolean;
  readonly seen: Signal<ReadonlySet<string>> = computed(() => new Set(this.keys()));

  constructor() {
    const raw = this.read();
    this.usable = raw !== undefined;
    this.firstRun = raw === null;
    this.keys.set(parseSeen(raw ?? null));
    this.listen();
  }

  isSeen(cue: AttentionCue): boolean {
    return this.seen().has(seenKey(cue));
  }

  markSeen(cue: AttentionCue): void {
    if (PERSISTENT_KINDS.has(cue.kind)) this.commit([seenKey(cue)]);
  }

  seedIfFirstRun(cues: readonly AttentionCue[]): void {
    if (this.firstRun && this.usable) this.commit(cues.filter((cue) => PERSISTENT_KINDS.has(cue.kind)).map(seenKey));
  }

  visible(cue: AttentionCue | null): AttentionCue | null {
    return cue !== null && PERSISTENT_KINDS.has(cue.kind) && this.isSeen(cue) ? null : cue;
  }

  private readonly halos = new HaloQueue();
  private readonly haloed = new Set<string>();

  /** Played this page load: a re-render never replays it. */
  hasHaloed(cue: AttentionCue): boolean {
    return this.haloed.has(seenKey(cue));
  }

  requestHalo(cue: AttentionCue, start: () => void): void {
    if (!this.hasHaloed(cue)) this.halos.request(seenKey(cue), ATTENTION_PRIORITY[cue.kind], start);
  }

  releaseHalo(key: string, played: boolean): void {
    if (played) this.haloed.add(key);
    this.halos.release(key);
  }

  /** null when absent, undefined when storage is unusable. */
  private read(): string | null | undefined {
    if (!this.storage) return undefined;
    try { return this.storage.getItem(SEEN_STORE_KEY); } catch { return undefined; }
  }

  private commit(adds: readonly string[]): void {
    const next = pruneSeen(this.keys(), adds);
    this.keys.set(next);
    if (!this.usable) return;
    try { this.storage!.setItem(SEEN_STORE_KEY, JSON.stringify(next)); } catch { this.usable = false; }
  }

  private listen(): void {
    const view = inject(DOCUMENT).defaultView;
    if (!view) return;
    const onStorage = (event: StorageEvent) => {
      if (event.key === SEEN_STORE_KEY || event.key === null) this.keys.set(parseSeen(event.newValue));
    };
    view.addEventListener('storage', onStorage);
    inject(DestroyRef).onDestroy(() => view.removeEventListener('storage', onStorage));
  }
}
