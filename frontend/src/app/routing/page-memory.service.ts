import { Injectable, Injector, Signal, computed, effect, inject, signal, untracked } from '@angular/core';
import { NavigationStart, Router } from '@angular/router';
import { Observable, ReplaySubject, Subscription, filter } from 'rxjs';

import { EventName, StreamState } from '../api/event-stream';

/** v249: a remembered page this old (or older) is a miss, dropped on read. */
export const PAGE_MEMORY_TTL_MS = 60_000;
/** v249: page entries kept (and, separately, shared reads); least recently used out. */
export const PAGE_MEMORY_CAP = 12;

/** Does this raised event invalidate what a page (or shared read) remembers? */
export type StalePredicate = (event: EventName) => boolean;

/** A read several pages make with the same URL, remembered once by URL. */
export interface SharedRead { readonly path: string; readonly staleOn: StalePredicate; }

/** v249 spec § 2/§ 7: Overview, Attribution, Execution and Edge all read
 *  performance for the same scope; one cache, keyed by the request URL. */
export const SHARED_READS: readonly SharedRead[] = [
  { path: '/api/v1/analytics/performance', staleOn: (event) => event === 'analytics' },
];

/** One page's remembered API bodies, by request URL (`urlWithParams`). */
export interface PageEntry {
  readonly key: string;
  readonly staleOn: StalePredicate;
  /** When its oldest body was fetched; moves back if an older one joins. */
  fetchedAt: number;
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
  /** When the oldest body was fetched: the age of any entry made from `bodies`. */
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

export type ServedStatus = 'updating' | 'failed';
export interface ServedMark { readonly key: string; readonly fetchedAt: number; readonly status: ServedStatus; }

/** What page memory needs from the event stream (v249 § 5, § 7):
 *  `EventStream` satisfies it. */
export interface StreamFollow {
  readonly state: () => StreamState;
  readonly reconnects: Observable<void>;
}

interface SharedEntry { readonly body: unknown; readonly fetchedAt: number; }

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
  private readonly shared = new Map<string, SharedEntry>();
  /** Shared tickets at or below a floor are dead: per URL (newest wins), per path (stale). */
  private readonly urlFloors = new Map<string, number>();
  private readonly pathFloors = new Map<string, number>();
  private tickets = 0;
  private ticketFloor = 0;
  private readonly servedMark = signal<ServedMark | null>(null);
  readonly served: Signal<ServedMark | null> = this.servedMark.asReadonly();
  /** Lowest recording seq still allowed to write, per page key. */
  private readonly keyFloors = new Map<string, number>();
  private readonly open = new Set<PageRecording>();
  private gen = 0;
  private seqs = 0;
  private scope: MemoryScope | null = null;
  private readonly on = signal(true);
  /** v249 § 5: set when the stream degrades, cleared by the next `resync`. */
  private readonly outage = signal(false);
  private readonly streamState = signal<(() => StreamState) | null>(null);
  private following: Subscription | null = null;
  private readonly injector = inject(Injector);
  /** Off when switched off, while the stream is degraded, and after an
   *  outage until the stream is live again (its first `resync`). */
  readonly enabled: Signal<boolean> = computed(() =>
    this.on() && !this.outage() && this.streamState()?.() !== 'degraded');

  constructor() {
    inject(Router).events
      .pipe(filter((event): event is NavigationStart => event instanceof NavigationStart))
      .subscribe((event) => {
        const mark = untracked(this.servedMark);
        if (mark && mark.key !== event.url) this.clearServed();
      });
  }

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
    const current = this.entries.get(recording.key);
    const live = current?.bodies === recording.bodies;
    // A settled recording is out of markStale's reach once its entry is gone.
    if (!live && recording.isSettled() && recording.firstBodyAt !== null) return;
    recording.firstBodyAt = Math.min(recording.firstBodyAt ?? now, now);
    this.keyFloors.set(recording.key, recording.seq);
    recording.bodies.set(url, structuredClone(body));
    if (status === 200) recording.statuses.delete(url);
    else recording.statuses.set(url, status);
    if (live) {
      current.fetchedAt = recording.firstBodyAt;
      return;
    }
    touch(this.entries, recording.key, {
      key: recording.key, staleOn: recording.staleOn, fetchedAt: recording.firstBodyAt,
      bodies: recording.bodies, statuses: recording.statuses, stale: false,
    });
  }

  /** A pass whose load threw: what it landed is not remembered, and it writes no more. */
  discard(recording: PageRecording): void {
    if (this.entries.get(recording.key)?.bodies === recording.bodies) this.entries.delete(recording.key);
    const floor = this.keyFloors.get(recording.key) ?? 0;
    this.keyFloors.set(recording.key, Math.max(floor, recording.seq + 1));
  }

  sharedReadFor(url: string): SharedRead | null {
    const path = pathOf(url);
    return SHARED_READS.find((read) => read.path === path) ?? null;
  }

  /** Taken when a shared read is issued; 0 (never writable) for any other URL. */
  sharedTicket(url: string): number {
    if (!this.sharedReadFor(url)) return 0;
    this.tickets += 1;
    return this.tickets;
  }

  sharedHit(url: string, now = Date.now()): unknown | undefined {
    const entry = this.isOn() ? this.shared.get(url) : undefined;
    if (!entry) return undefined;
    if (now - entry.fetchedAt >= PAGE_MEMORY_TTL_MS) {
      this.shared.delete(url);
      return undefined;
    }
    touch(this.shared, url, entry);
    return structuredClone(entry.body);
  }

  /** When the remembered shared read was fetched; undefined when there is none. */
  sharedFetchedAt(url: string): number | undefined {
    return this.shared.get(url)?.fetchedAt;
  }

  recordShared(url: string, body: unknown, ticket: number, now = Date.now()): void {
    if (!this.isOn() || ticket <= this.sharedFloor(url)) return;
    this.urlFloors.set(url, ticket);
    touch(this.shared, url, { body: structuredClone(body), fetchedAt: now });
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
    for (const read of SHARED_READS) {
      if (read.staleOn(event)) this.dropShared(read.path);
    }
  }

  clear(): void {
    this.gen += 1;
    this.entries.clear();
    this.keyFloors.clear();
    this.shared.clear();
    this.urlFloors.clear();
    this.pathFloors.clear();
    this.ticketFloor = this.tickets;
    this.servedMark.set(null);
  }

  /** Switched off: empties memory and serves nothing. */
  setEnabled(on: boolean): void {
    if (!on) this.clear();
    this.on.set(on);
  }

  /**
   * v249 § 5/§ 7: page memory follows the event stream. Every `resync` (a
   * reconnect) empties it -- events raised while the stream was down, or lost
   * to an admin restart resetting the broker, could otherwise leave an
   * invalidated page looking fresh. Entering `degraded` empties it too, and
   * nothing is served or written until the stream is live again: the
   * degraded poller raises only the page on screen's events, so other
   * entries could no longer be marked stale. Called once, by
   * RouteRefreshService; a second call is ignored.
   */
  followStream(stream: StreamFollow): void {
    if (this.following) return;
    this.streamState.set(stream.state);
    this.following = stream.reconnects.subscribe(() => {
      this.clear();
      this.outage.set(false);
    });
    effect(() => {
      if (stream.state() !== 'degraded') return;
      untracked(() => {
        this.outage.set(true);
        this.clear();
      });
    }, { injector: this.injector });
  }

  showServed(key: string, fetchedAt: number): void {
    this.servedMark.set({ key, fetchedAt, status: 'updating' });
  }

  settleServed(key: string, ok: boolean): void {
    const mark = untracked(this.servedMark);
    if (mark?.key !== key) return;
    this.servedMark.set(ok ? null : { ...mark, status: 'failed' });
  }

  markServedUpdating(key: string): void {
    const mark = untracked(this.servedMark);
    if (mark?.key === key) this.servedMark.set({ ...mark, status: 'updating' });
  }

  clearServed(): void {
    this.servedMark.set(null);
  }

  private isOn(): boolean {
    return untracked(this.enabled);
  }

  private mayWrite(recording: PageRecording): boolean {
    return this.isOn() && recording.generation === this.gen
      && recording.seq >= (this.keyFloors.get(recording.key) ?? 0);
  }

  private bumpKey(key: string): void {
    this.seqs += 1;
    this.keyFloors.set(key, this.seqs);
  }

  private sharedFloor(url: string): number {
    return Math.max(this.ticketFloor, this.urlFloors.get(url) ?? 0, this.pathFloors.get(pathOf(url)) ?? 0);
  }

  private dropShared(path: string): void {
    this.pathFloors.set(path, this.tickets);
    for (const url of [...this.shared.keys()]) {
      if (pathOf(url) === path) this.shared.delete(url);
    }
  }
}
