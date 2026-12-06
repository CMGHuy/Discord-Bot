import { describe, expect, it } from 'vitest';

import { allSources } from './testing/all-sources';
import { confirmTagsMissingHold } from './testing/confirm';

/* v254 §2: every <sb-confirm-dialog> in production code says whether its
 * action needs a hold. A missing [requireHold] fails here with file:line,
 * before any build or page spec meets it. Spec fixtures are out of scope
 * (allSources() skips *.spec.ts); they bind it anyway, or NG0950 throws. */
describe('sb-confirm-dialog call sites (v254 §2)', () => {
  const sources = allSources().filter((s) => s.name.startsWith('app/') && s.name.endsWith('.ts'));

  it('walks the whole app, not an empty directory', () => {
    expect(sources.length).toBeGreaterThan(200);
  });

  it('finds at least the 17 production sites of the v254 census', () => {
    const tags = sources.reduce((n, s) => n + (s.source.match(/<sb-confirm-dialog\b/g) ?? []).length, 0);
    expect(tags).toBeGreaterThanOrEqual(17);
  });

  it('binds [requireHold] at every one of them', () => {
    expect(sources.flatMap((s) => confirmTagsMissingHold(s.name, s.source))).toEqual([]);
  });
});
