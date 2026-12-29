import { signal } from '@angular/core';

import { Viewport, ViewportService } from '../breakpoints';

/**
 * A `ViewportService` for specs (v254). jsdom never matches a media query,
 * so a spec that needs a width or a pointer provides this instead:
 * `{ provide: ViewportService, useValue: viewportStub('lg', { finePointer: true }) }`.
 * isPhone/isNarrow are derived exactly as the service derives them.
 * `listboxSelect` (v277 §2.2) is its own option, false by default, so a spec that drives sb-select states its mode: `{ listboxSelect: true }` for the listbox, nothing for the native select.
 */
export function viewportStub(
  viewport: Viewport,
  opts: { finePointer?: boolean; listboxSelect?: boolean } = {},
): Partial<ViewportService> {
  return {
    viewport: signal(viewport),
    isPhone: signal(viewport === 'xs'),
    isNarrow: signal(viewport === 'xs' || viewport === 'sm'),
    finePointer: signal(opts.finePointer ?? false),
    listboxSelect: signal(opts.listboxSelect ?? false),
  };
}
