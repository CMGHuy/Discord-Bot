import { HttpErrorResponse, HttpEvent, HttpHandlerFn, HttpInterceptorFn, HttpRequest, HttpResponse } from '@angular/common/http';
import { inject } from '@angular/core';
import { Observable, finalize, of, tap, throwError } from 'rxjs';

import { FRESH_HEADER } from '../api/fresh-request.service';
import { MemoryScope, PageMemoryService } from './page-memory.service';

const NOT_FOUND = 404;

const isUnauthorized = (error: unknown): boolean =>
  error instanceof HttpErrorResponse && error.status === 401;

/** A 404 is a measured answer (a day without trades), not a failed read. */
const isNotFound = (error: unknown): error is HttpErrorResponse =>
  error instanceof HttpErrorResponse && error.status === NOT_FOUND;

/** A remembered body for this GET, or undefined to go to the network.
 *  Only inside a page scope: a store's own reload outside one (snapshot
 *  follower, filter change) always fetches. */
function remembered(memory: PageMemoryService, scope: MemoryScope | null, url: string): unknown | undefined {
  if (scope === null) return undefined;
  if (scope.kind === 'replay') {
    const body = memory.entryBody(scope.entry, url);
    if (body !== undefined) return body;
  }
  return memory.sharedHit(url);
}

function fetchAndRecord(
  memory: PageMemoryService, scope: MemoryScope | null, req: HttpRequest<unknown>, next: HttpHandlerFn,
): Observable<HttpEvent<unknown>> {
  const url = req.urlWithParams;
  const recording = scope?.kind === 'record' ? scope.recording : null;
  const ticket = memory.sharedTicket(url);
  let failed = false;
  recording?.track();
  const fetched = next(req).pipe(
    tap({
      next: (event) => {
        if (!(event instanceof HttpResponse) || !event.ok) return;
        if (recording) memory.recordBody(recording, url, event.body);
        memory.recordShared(url, event.body, ticket);
      },
      error: (error: unknown) => {
        // Partner, 2026-11-26: remembered (body + status) and replayed as a
        // 404, so the store's notFoundAsNull runs as on a fresh load; the pass
        // stays clean. Every other error fails it and records nothing.
        if (isNotFound(error)) {
          if (recording) memory.recordBody(recording, url, error.error, Date.now(), NOT_FOUND);
          return;
        }
        failed = true;
        if (isUnauthorized(error)) memory.clear();
      },
    }),
    // A cancel is no failure: only a non-404 error marks the load failed.
    finalize(() => recording?.untrack(!failed)),
  );
  // Deliver back inside the scope: a request a response handler issues
  // (a chained read) is recorded with the page too.
  return scope?.kind === 'record' ? memory.within(scope, fetched) : fetched;
}

/**
 * v249 page memory, innermost in app.config's chain: answers a remembered
 * GET without the network inside a replay scope (and a fresh shared read
 * inside any page scope), records bodies inside a record scope (a 404 with
 * its status, replayed as a 404), never touches a fresh-marked GET or a
 * non-GET, and empties the cache on a 401.
 */
export const pageMemoryInterceptor: HttpInterceptorFn = (req, next) => {
  const memory = inject(PageMemoryService);
  if (req.method !== 'GET') {
    return next(req).pipe(tap({ error: (error: unknown) => { if (isUnauthorized(error)) memory.clear(); } }));
  }
  const url = req.urlWithParams;
  const scope = memory.currentScope();
  const body = req.headers.has(FRESH_HEADER) ? undefined : remembered(memory, scope, url);
  if (body === undefined) return fetchAndRecord(memory, scope, req, next);
  // A body reaching a record scope here is a shared copy: it ages the page
  // from when it was fetched, not from now.
  if (scope?.kind === 'record') memory.recordBody(scope.recording, url, body, memory.sharedFetchedAt(url));
  if (scope?.kind === 'replay' && memory.entryStatus(scope.entry, url) === NOT_FOUND) {
    return throwError(() => new HttpErrorResponse({ status: NOT_FOUND, statusText: 'Not Found', url, error: body }));
  }
  return of(new HttpResponse({ status: 200, statusText: 'OK', url, body }));
};
