import { Injectable, Signal, signal, untracked } from '@angular/core';
import { Observable, ReplaySubject } from 'rxjs';

import { EventName } from '../api/event-stream';

/** v249: a remembered page this old (or older) is a miss, dropped on read. */
export const PAGE_MEMORY_TTL_MS = 60_000;
/** v249: page entries kept (and, separately, shared reads); least recently used out. */
export const PAGE_MEMORY_CAP = 12;

/** Does this raised event invalidate what a page (or shared read) remembers? */
export type StalePredicate = (event: EventName) => boolean;

/** One page's remembered API bodies, by request URL (`urlWithParams`). */
export interface PageEntry {
  readonly key: string;
  readonly staleOn: StalePredicate;
  readonly fetchedAt: number;
  readonly bodies: Map<string, unknown>;
  /** Non-200 answers kept as answers (a 404, V249-6), by URL; absent = 200. */
  readonly statuses: Map<string, number>;
  stale: boolean;
}

/** One load of one page, in flight. The interceptor tracks each GET it
 *  issues; `settled` emits once, after `seal()` and the last untrack:
 *  `true` when every request succeeded (or none was needed). */
export class PageRecording {
  /** The bodies this pass landed; becomes its entry's map. */
  readonly bodies = new Map<string, unknown>();
  /** Their non-200 statuses; becomes its entry's map. */
  readonly statuses = new Map<string, number>();
  /** When the first body landed: the age of any entry made from `bodies`. */
  firstBodyAt: number | null = null;
  private inFlight = 0;
  private sealed = false;
  private failed = false;
  private done = false;
  private readonly result = new ReplaySubject<boolean>(1);
  readonly settled: Observable<boolean> = this.result.asObservable();

  constructor(
    readonly key: string,
    readonly staleOn: StalePredicate,
    readonly generation: number,
    readonly seq: number,
    private readonly onSettled: (recording: PageRecording) => void,
  ) {}

  track(): void { this.inFlight += 1; }

  untrack(ok: boolean): void {
    this.inFlight = Math.max(0, this.inFlight - 1);
    if (!ok) this.failed = true;
    this.check();
  }

  isSettled(): boolean { return this.done; }

  seal(): void {
    this.sealed = true;
    this.check();
  }

  private check(): void {
    if (this.done || !this.sealed || this.inFlight > 0) return;
    this.done = true;
    this.onSettled(this);
    this.result.next(!this.failed);
    this.result.complete();
  }
}

export type MemoryScope =
  | { readonly kind: 'record'; readonly recording: PageRecording }
  | { readonly kind: 'replay'; readonly entry: PageEntry };

export const pathOf = (url: string): string => url.split('?')[0];

/** Re-insert as most recent, then drop the least recent past the cap. */
export function touch<V>(map: Map<string, V>, key: string, value: V): void {
  map.delete(key);
  map.set(key, value);
  while (map.size > PAGE_MEMORY_CAP) {
    const oldest = map.keys().next().value;
    if (oldest === undefined) return;
    map.delete(oldest);
  }
}

/**
 * v249: page memory -- API bodies of recent page loads, never store state.
 * A page revisited inside PAGE_MEMORY_TTL_MS replays its bodies through the
 * same stores (`PageLoader`), so the live-values overlay patches it exactly
 * like a fresh load. Nothing is persisted: a browser reload starts empty.
 * Internal signal reads go through `untracked`: a store effect that opens a
 * page must never start depending on this service.
 */
@Injectable({ providedIn: 'root' })
export class PageMemoryService {
  private readonly entries = new Map<string, PageEntry>();
  /** Lowest recording seq still allowed to write, per page key. */
  private readonly keyFloors = new Map<string, number>();
  private readonly open = new Set<PageRecording>();
  private gen = 0;
  private seqs = 0;
  private scope: MemoryScope | null = null;
  private readonly on = signal(true);
  readonly enabled: Signal<boolean> = this.on.asReadonly();

  generation(): number { return this.gen; }

  currentScope(): MemoryScope | null { return this.scope; }

  /** Run `source`'s subscribe and every notification it delivers inside
   *  `scope`: requests issued then (also from a response handler) see it. */
  within<T>(scope: MemoryScope, source: Observable<T>): Observable<T> {
    return new Observable<T>((subscriber) => {
      const inScope = <R>(fn: () => R): R => {
        const previous = this.scope;
        this.scope = scope;
        try {
          return fn();
        } finally {
          this.scope = previous;
        }
      };
      const inner = inScope(() => source.subscribe({
        next: (value) => inScope(() => subscriber.next(value)),
        error: (error: unknown) => inScope(() => subscriber.error(error)),
        complete: () => inScope(() => subscriber.complete()),
      }));
      return () => inner.unsubscribe();
    });
  }

  hit(key: string, now = Date.now()): PageEntry | null {
    const entry = this.isOn() ? this.entries.get(key) : undefined;
    if (!entry) return null;
    if (entry.stale || now - entry.fetchedAt >= PAGE_MEMORY_TTL_MS) {
      this.entries.delete(key);
      return null;
    }
    touch(this.entries, key, entry);
    return entry;
  }

  entryBody(entry: PageEntry, url: string): unknown | undefined {
    return entry.bodies.has(url) ? structuredClone(entry.bodies.get(url)) : undefined;
  }

  /** The status a remembered answer came with: 404 for a measured not-found, else 200. */
  entryStatus(entry: PageEntry, url: string): number {
    return entry.statuses.get(url) ?? 200;
  }

  beginRecording(key: string, staleOn: StalePredicate): PageRecording {
    this.seqs += 1;
    const recording = new PageRecording(key, staleOn, this.gen, this.seqs, (done) => this.open.delete(done));
    this.open.add(recording);
    return recording;
  }

  /** `status`: 200 for a 2xx body; V249-6 passes 404 for a measured not-found. */
  recordBody(recording: PageRecording, url: string, body: unknown, now = Date.now(), status = 200): void {
    if (!this.mayWrite(recording)) return;
    const live = this.entries.get(recording.key)?.bodies === recording.bodies;
    // A settled recording is out of markStale's reach once its entry is gone.
    if (!live && recording.isSettled() && recording.firstBodyAt !== null) return;
    recording.firstBodyAt ??= now;
    this.keyFloors.set(recording.key, recording.seq);
    recording.bodies.set(url, structuredClone(body));
    if (status === 200) recording.statuses.delete(url);
    else recording.statuses.set(url, status);
    if (live) return;
    touch(this.entries, recording.key, {
      key: recording.key, staleOn: recording.staleOn, fetchedAt: recording.firstBodyAt,
      bodies: recording.bodies, statuses: recording.statuses, stale: false,
    });
  }

  /** Every raised event, before any throttle (V249-8 calls this). */
  markStale(event: EventName): void {
    for (const entry of this.entries.values()) {
      if (!entry.staleOn(event)) continue;
      entry.stale = true;
      this.bumpKey(entry.key);
    }
    for (const recording of this.open) {
      if (recording.staleOn(event)) this.bumpKey(recording.key);
    }
  }

  clear(): void {
    this.gen += 1;
    this.entries.clear();
    this.keyFloors.clear();
  }

  /** Off (degraded stream, V249-14) empties memory and serves nothing. */
  setEnabled(on: boolean): void {
    if (!on) this.clear();
    this.on.set(on);
  }

  private isOn(): boolean {
    return untracked(this.on);
  }

  private mayWrite(recording: PageRecording): boolean {
    return this.isOn() && recording.generation === this.gen
      && recording.seq >= (this.keyFloors.get(recording.key) ?? 0);
  }

  private bumpKey(key: string): void {
    this.seqs += 1;
    this.keyFloors.set(key, this.seqs);
  }
}
