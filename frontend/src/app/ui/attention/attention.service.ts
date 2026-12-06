import { DOCUMENT } from '@angular/common';
import { DestroyRef, Injectable, InjectionToken, Signal, computed, inject, signal } from '@angular/core';

import { ATTENTION_PRIORITY, AttentionCue, PERSISTENT_KINDS, seenKey } from './attention';
import { MotionService } from '../motion/motion.service';
import { HaloQueue } from './halo-queue';

export const SEEN_STORE_KEY = 'sb.attention.seen';
export const SEEN_LIMIT = 500;
export const ANNOUNCE_CLEAR_MS = 4000;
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
    inject(DestroyRef).onDestroy(() => clearTimeout(this.clearTimer));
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

  private readonly motion = inject(MotionService);
  private readonly away = signal<ReadonlyMap<string, Element>>(new Map());
  /** Persistent cues whose halo waits for their row to scroll in (spec §2.2). */
  readonly offscreen: Signal<ReadonlyMap<string, Element>> = this.away.asReadonly();
  private readonly announced = new Set<string>();
  private readonly polite = signal('');
  private readonly assertive = signal('');
  readonly politeMessage: Signal<string> = this.polite.asReadonly();
  readonly assertiveMessage: Signal<string> = this.assertive.asReadonly();
  private clearTimer: ReturnType<typeof setTimeout> | undefined;
  private readonly listeners = new Set<(cue: AttentionCue) => void>();

  /** v254 §4: called once per cue, when announce() speaks it. Returns the unsubscribe. */
  onEvent(listener: (cue: AttentionCue) => void): () => void {
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  }

  setOffscreen(key: string, el: Element | null): void {
    const map = this.away();
    if ((map.get(key) ?? null) === el) return;
    const next = new Map(map);
    if (el) next.set(key, el);
    else next.delete(key);
    this.away.set(next);
  }

  offscreenIn(scope: Element): number {
    return this.waitingIn(scope).length;
  }

  jumpTo(scope: Element): void {
    this.waitingIn(scope)[0]?.scrollIntoView?.({ block: 'center', behavior: this.motion.animate() ? 'smooth' : 'auto' });
  }

  /** Once per event per page load; stop and gap interrupt (spec §2.2). Batched until ANNOUNCE_CLEAR_MS of quiet. */
  announce(cue: AttentionCue): void {
    const key = seenKey(cue);
    if (!cue.announce || !cue.id || this.announced.has(key)) return;
    this.announced.add(key);
    const text = cue.announce;
    (cue.assertive ? this.assertive : this.polite).update((now) => (now ? `${now}. ${text}` : text));
    clearTimeout(this.clearTimer);
    this.clearTimer = setTimeout(() => {
      this.polite.set('');
      this.assertive.set('');
    }, ANNOUNCE_CLEAR_MS);
    for (const listener of [...this.listeners]) listener(cue);
  }

  private waitingIn(scope: Element): Element[] {
    return [...this.away().values()]
      .filter((el) => scope.contains(el))
      .sort((a, b) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1));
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
