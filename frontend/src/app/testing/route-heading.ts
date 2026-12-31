import { TestBed } from '@angular/core/testing';

import { RouteTitleService } from '../routing/route-title.service';

/**
 * The page's heading as the shell's bar draws it (v277 §3.1, correction 1):
 * the detail a page named through setDetail, else the route title.
 *
 * Page specs assert this rather than an `<h1>`: the one `<h1>` moves from
 * sb-page into the bar (V277-58), and a single shell test owns "exactly one
 * h1 per route". The assertion holds on either side of that move.
 */
export function routeHeading(): string {
  return TestBed.inject(RouteTitleService).heading();
}
