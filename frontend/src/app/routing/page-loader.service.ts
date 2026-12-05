import { HttpErrorResponse } from '@angular/common/http';
import { Injectable, inject, untracked } from '@angular/core';
import { ActivatedRouteSnapshot } from '@angular/router';
import { EMPTY, Observable, Subscription, catchError, defer, merge, take } from 'rxjs';

import { ApiError } from '../api/api-error';
import { FreshRequestService } from '../api/fresh-request.service';
import { PageMemoryService, PageRecording, StalePredicate } from './page-memory.service';
import { RESOLVER_ROUTE_DATA, ResolverRouteData } from './route-metadata';

export interface PageOpen { readonly key: string; readonly staleOn: StalePredicate; }
export interface PageOpenOptions { readonly background?: boolean; }

/** The `refreshOn` of the deepest route carrying resolver data, bound to that
 *  snapshot (spec § 7). No such route: every event marks the page stale. */
export function staleOnRoute(route: ActivatedRouteSnapshot): StalePredicate {
  let match: ActivatedRouteSnapshot | null = null;
  for (let at: ActivatedRouteSnapshot | null = route; at; at = at.firstChild ?? null) {
    if (at.data?.[RESOLVER_ROUTE_DATA]) match = at;
  }
  const meta = match?.data[RESOLVER_ROUTE_DATA] as ResolverRouteData | undefined;
  if (!match || !meta) return () => true;
  const owner = match;
  return (event) => meta.refreshOn(event, owner);
}

interface LastOpen { readonly page: PageOpen; readonly load: () => Observable<void>; }

/**
 * v249: every page load goes through here. A hit replays the remembered
 * bodies through the same load (the stores land them synchronously), shows
 * the "as of" mark and refreshes in the background; a miss loads as before.
 */
@Injectable({ providedIn: 'root' })
export class PageLoader {
  private readonly memory = inject(PageMemoryService);
  private readonly fresh = inject(FreshRequestService);
  /** The record pass whose outcome settles the mark on screen. */
  private owner: PageRecording | null = null;
  private last: LastOpen | null = null;
  private retrying: Subscription | null = null;

  open(page: PageOpen, load: () => Observable<void>, options: PageOpenOptions = {}): Observable<void> {
    return defer(() => {
      this.stopRetry();
      this.last = { page, load };
      const entry = options.background ? null : this.memory.hit(page.key);
      const owns = entry !== null || untracked(this.memory.served)?.key === page.key;
      if (entry === null) return this.recordPass(page, load, owns);
      this.memory.showServed(page.key, entry.fetchedAt);
      // A replay that fails is dropped: merge must still run the record pass, which settles the mark.
      const replay = this.memory.within({ kind: 'replay', entry }, defer(load)).pipe(catchError(() => EMPTY));
      return merge(replay, this.recordPass(page, load, owns));
    });
  }

  /** The mark's Retry: the served page's last load again, fresh. */
  retry(): void {
    const mark = untracked(this.memory.served);
    const last = this.last;
    if (!mark || last?.page.key !== mark.key) return;
    this.stopRetry();
    this.memory.markServedUpdating(mark.key);
    this.retrying = this.fresh.markFresh(() =>
      this.recordPass(last.page, last.load, true).subscribe({ error: () => undefined }));
  }

  private recordPass(page: PageOpen, load: () => Observable<void>, owns: boolean): Observable<void> {
    return new Observable<void>((subscriber) => {
      const recording = this.memory.beginRecording(page.key, page.staleOn);
      let ended = false;
      let cancelled = false;
      if (owns) this.own(recording, () => !cancelled);
      // The load holds the pass open: a throw after its last response must still be able to fail it.
      recording.track();
      const end = (ok: boolean): void => { ended = true; recording.untrack(ok); };
      const inner = this.memory.within({ kind: 'record', recording }, defer(load)).subscribe({
        next: (value) => subscriber.next(value),
        error: (error: unknown) => { end(this.judge(recording, error)); subscriber.error(error); },
        complete: () => { end(true); subscriber.complete(); },
      });
      recording.seal();
      return () => {
        const abandoned = !ended;
        if (abandoned) cancelled = true;
        inner.unsubscribe();
        if (abandoned) end(true);
      };
    });
  }

  /** False when the load itself threw: no request counted that, and its bodies must not be
   *  replayed. An HTTP error was already judged request by request (a 404 is an answer). */
  private judge(recording: PageRecording, error: unknown): boolean {
    if (error instanceof ApiError || error instanceof HttpErrorResponse) return true;
    this.memory.discard(recording);
    return false;
  }

  private own(recording: PageRecording, live: () => boolean): void {
    this.owner = recording;
    recording.settled.pipe(take(1)).subscribe((ok) => {
      if (this.owner !== recording || !live()) return;
      this.owner = null;
      this.memory.settleServed(recording.key, ok);
    });
  }

  private stopRetry(): void {
    this.retrying?.unsubscribe();
    this.retrying = null;
  }
}
